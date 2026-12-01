"""测乙（红）：总览不得把错类映证当齐套假绿。

事故夹具「dashboard shadow as official」复现：official+active 证落在未封样矿样上，
账实漂移。总览正式指标须零增，错类证须单列异常，禁大屏糊弄。
本测修复前必须见红，修复后转绿。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod

dbmod.DB_PATH = ROOT / "data" / "test_dash_shadow_fake.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    dbmod.DB_PATH = ROOT / "data" / "test_dash_shadow_fake.db"
    if dbmod.DB_PATH.exists():
        dbmod.DB_PATH.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def _login(client, username="assayer", password="assay123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _plant_drift_cert(code: str, sample_id: int) -> None:
    """事故夹具：绕过写路径直接落错类证（official+active 压在未封样矿样上）。"""
    with dbmod.connect() as conn:
        conn.execute(
            "INSERT INTO grade_certs(code,sample_id,assay_run_id,cert_kind,status,cu_grade,fe_grade,au_grade,"
            "issued_at,issued_by,note) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (code, sample_id, None, "official", "active", 21.0, 15.0, 0.1, time.time(), "assayer", "漂移错类证"),
        )
        conn.commit()


def test_misclassed_cert_not_counted_as_official(client):
    h = _login(client)
    stamp = int(time.time() * 1000)
    lot = client.post(
        "/api/lots",
        headers=h,
        json={"code": f"LOT-FK-{stamp}", "mine_id": 1, "ore_kind": "铜精矿", "gross_tonnes": 500},
    ).json()
    sample = client.post(
        "/api/samples",
        headers=h,
        json={"code": f"SMP-FK-{stamp}", "lot_id": lot["id"], "weight_kg": 1.8},
    ).json()
    assert sample["status"] == "draft"
    before = client.get("/api/dashboard", headers=h).json()
    _plant_drift_cert(f"GC-DRIFT-{stamp}", sample["id"])
    after = client.get("/api/dashboard", headers=h).json()
    # 甲路径口径：错类映证整笔不计，总览正式指标零增。
    assert after["official_grade_certs"] == before["official_grade_certs"]
    # 禁大屏糊弄：错类证须单列异常口径，不得当齐套假绿。
    assert after["misclassed_certs"] == before.get("misclassed_certs", 0) + 1


def test_dashboard_official_matches_joint_ledger(client):
    h = _login(client)
    grades = client.get("/api/grades", headers=h).json()
    samples = {s["id"]: s for s in client.get("/api/samples", headers=h).json()}
    official_true = sum(
        1
        for g in grades
        if g["cert_kind"] == "official"
        and g["status"] == "active"
        and samples[g["sample_id"]]["status"] == "sealed"
    )
    drift_true = sum(
        1
        for g in grades
        if g["cert_kind"] == "official"
        and g["status"] == "active"
        and samples[g["sample_id"]]["status"] != "sealed"
    )
    d = client.get("/api/dashboard", headers=h).json()
    # 联查对账：总览正式口径须与证册×封样联查结果一致。
    assert d["official_grade_certs"] == official_true
    assert d["misclassed_certs"] == drift_true
