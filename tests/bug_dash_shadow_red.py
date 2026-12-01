"""测甲（红）：总览求值不得把 shadow 证计入正式 official 指标。

缺陷「总览映证错类埋雷」：dashboard_svc 求值 shadow 当 official，致账实漂移。
本测盯「shadow 仍写正式 official 指标」，修复前必须见红，修复后转绿。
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

dbmod.DB_PATH = ROOT / "data" / "test_dash_shadow_red.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    dbmod.DB_PATH = ROOT / "data" / "test_dash_shadow_red.db"
    if dbmod.DB_PATH.exists():
        dbmod.DB_PATH.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def _login(client, username="assayer", password="assay123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _ledger_truth(client, h):
    """联查对账：正式口径 = official+active 且矿样已封样；shadow 草案单列。"""
    grades = client.get("/api/grades", headers=h).json()
    samples = {s["id"]: s for s in client.get("/api/samples", headers=h).json()}
    official = 0
    shadow = 0
    for g in grades:
        if g["status"] != "active":
            continue
        if g["cert_kind"] == "official" and samples[g["sample_id"]]["status"] == "sealed":
            official += 1
        elif g["cert_kind"] == "shadow":
            shadow += 1
    return official, shadow


def test_dashboard_excludes_shadow_from_official(client):
    h = _login(client)
    official_true, shadow_true = _ledger_truth(client, h)
    assert shadow_true >= 1, "种子夹具应含影子草案 GC-CU-SH01"
    d = client.get("/api/dashboard", headers=h).json()
    # 求值须分 shadow 与 official，禁一股脑绿：正式指标只认正式证。
    assert d["official_grade_certs"] == official_true
    # 影子草案须单列成自己的口径，不得混进正式绿。
    assert d["shadow_grade_certs"] == shadow_true


def test_shadow_write_never_moves_official_metric(client):
    h = _login(client)
    before = client.get("/api/dashboard", headers=h).json()
    code = f"GC-SH-{int(time.time() * 1000)}"
    r = client.post(
        "/api/grades/shadow",
        headers=h,
        json={"code": code, "sample_id": 2, "assay_run_id": 1, "cu_grade": 19.5},
    )
    assert r.status_code == 200, r.text
    after = client.get("/api/dashboard", headers=h).json()
    # 乙路径口径：影子草案落册，正式指标零增。
    assert after["official_grade_certs"] == before["official_grade_certs"]
    assert after["shadow_grade_certs"] == before["shadow_grade_certs"] + 1
