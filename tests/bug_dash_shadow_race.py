"""争用测（红）：跑次双抢「映证修链锁」，败阵只痕，证册不动。

并发位定为「映证修链锁」：同一矿样修链上并发出正式证，仅一跑次可写，
败方 409 只留审计痕；总览正式指标恰增一，不多不少。
本测修复前必须见红，修复后转绿。
"""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod

dbmod.DB_PATH = ROOT / "data" / "test_dash_shadow_race.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402

RACERS = 8


@pytest.fixture(scope="module")
def client():
    dbmod.DB_PATH = ROOT / "data" / "test_dash_shadow_race.db"
    if dbmod.DB_PATH.exists():
        dbmod.DB_PATH.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def _login(client, username="assayer", password="assay123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _sealed_sample_with_assay(client, h, stamp):
    lot = client.post(
        "/api/lots",
        headers=h,
        json={"code": f"LOT-RC-{stamp}", "mine_id": 1, "ore_kind": "铜精矿", "gross_tonnes": 800},
    ).json()
    sample = client.post(
        "/api/samples",
        headers=h,
        json={"code": f"SMP-RC-{stamp}", "lot_id": lot["id"], "weight_kg": 2.4},
    ).json()
    r = client.post(f"/api/samples/{sample['id']}/seal", headers=h)
    assert r.status_code == 200, r.text
    assay = client.post(
        "/api/assays",
        headers=h,
        json={"code": f"ASY-RC-{stamp}", "sample_id": sample["id"], "bench_id": 1},
    ).json()
    r = client.post(f"/api/assays/{assay['id']}/complete", headers=h, json={"cu_pct": 22.0})
    assert r.status_code == 200, r.text
    return sample, assay


def test_concurrent_official_issue_single_winner(client):
    h = _login(client)
    stamp = int(time.time() * 1000)
    sample, assay = _sealed_sample_with_assay(client, h, stamp)
    dash_before = client.get("/api/dashboard", headers=h).json()

    def hit(i):
        cc = TestClient(app)
        return cc.post(
            "/api/grades/official",
            headers=h,
            json={
                "code": f"GC-RC-{stamp}-{i}",
                "sample_id": sample["id"],
                "assay_run_id": assay["id"],
            },
        )

    with ThreadPoolExecutor(RACERS) as ex:
        responses = list(ex.map(hit, range(RACERS)))
    statuses = sorted(r.status_code for r in responses)
    # 双抢「映证修链锁」：仅一跑次升正，其余 409 败阵。
    assert statuses == [200] + [409] * (RACERS - 1), statuses

    grades = client.get("/api/grades", headers=h).json()
    mine = [
        g
        for g in grades
        if g["sample_id"] == sample["id"] and g["cert_kind"] == "official" and g["status"] == "active"
    ]
    # 证册不动：恰一证落册，败方证号不得出现。
    assert len(mine) == 1, [g["code"] for g in mine]
    winner_code = mine[0]["code"]
    for i in range(RACERS):
        code = f"GC-RC-{stamp}-{i}"
        if code != winner_code:
            assert all(g["code"] != code for g in grades), code

    # 总览正式指标恰增一。
    dash_after = client.get("/api/dashboard", headers=h).json()
    assert dash_after["official_grade_certs"] == dash_before["official_grade_certs"] + 1

    # 败阵只痕：每个败方须在审计留痕，且未写证册。
    audits = client.get("/api/audit", headers=h, params={"action": "grade"}).json()
    traces = [a for a in audits if a["action"] in ("grade.contention", "grade.chain_reject")]
    assert len(traces) >= RACERS - 1, [a["action"] for a in audits]
