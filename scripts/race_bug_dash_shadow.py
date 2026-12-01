"""压测「映证修链锁」：race_bug_dash_shadow。

缺陷「总览映证错类埋雷」的争用面压测：同一矿样修链上 32 个跑次并发出正式证，
仅一跑次可写正式证，败方 409 只留审计痕，证册不动，总览正式指标恰增一。

用法：python scripts/race_bug_dash_shadow.py
"""
from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import db as dbmod  # noqa: E402

dbmod.DB_PATH = ROOT / "data" / "stress_race_bug_dash_shadow.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()
dbmod.init_db()

from app import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

RACERS = 32


def main() -> int:
    failures = []
    with TestClient(app) as client:
        r = client.post("/api/auth/login", json={"username": "assayer", "password": "assay123"})
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        stamp = int(time.time() * 1000)
        lot = client.post(
            "/api/lots", headers=h,
            json={"code": f"LOT-ST-{stamp}", "mine_id": 1, "ore_kind": "铜精矿", "gross_tonnes": 900},
        ).json()
        sample = client.post(
            "/api/samples", headers=h,
            json={"code": f"SMP-ST-{stamp}", "lot_id": lot["id"], "weight_kg": 2.2},
        ).json()
        assert client.post(f"/api/samples/{sample['id']}/seal", headers=h).status_code == 200
        assay = client.post(
            "/api/assays", headers=h,
            json={"code": f"ASY-ST-{stamp}", "sample_id": sample["id"], "bench_id": 1},
        ).json()
        assert client.post(
            f"/api/assays/{assay['id']}/complete", headers=h, json={"cu_pct": 21.5}
        ).status_code == 200

        dash_before = client.get("/api/dashboard", headers=h).json()

        def hit(i):
            cc = TestClient(app)
            return cc.post(
                "/api/grades/official", headers=h,
                json={"code": f"GC-ST-{stamp}-{i}", "sample_id": sample["id"], "assay_run_id": assay["id"]},
            )

        t0 = time.time()
        with ThreadPoolExecutor(RACERS) as ex:
            responses = list(ex.map(hit, range(RACERS)))
        elapsed = time.time() - t0
        statuses = sorted(r.status_code for r in responses)

        ok = statuses.count(200)
        rejected = statuses.count(409)
        print(f"[race] {RACERS} 跑次双抢映证修链锁：200×{ok} 409×{rejected} 其它×{len(statuses) - ok - rejected}（{elapsed:.2f}s）")
        if statuses != [200] + [409] * (RACERS - 1):
            failures.append(f"状态码分布异常：{statuses}")

        grades = client.get("/api/grades", headers=h).json()
        mine = [
            g for g in grades
            if g["sample_id"] == sample["id"] and g["cert_kind"] == "official" and g["status"] == "active"
        ]
        print(f"[race] 证册落正式证 {len(mine)} 张（期望恰 1）")
        if len(mine) != 1:
            failures.append(f"证册正式证数 {len(mine)} != 1：{[g['code'] for g in mine]}")

        dash_after = client.get("/api/dashboard", headers=h).json()
        delta = dash_after["official_grade_certs"] - dash_before["official_grade_certs"]
        print(f"[race] 总览正式指标增量 {delta}（期望恰 1）；影子 {dash_after['shadow_grade_certs']} 错类 {dash_after['misclassed_certs']}")
        if delta != 1:
            failures.append(f"总览正式指标增量 {delta} != 1")

        audits = client.get("/api/audit", headers=h, params={"action": "grade", "limit": 500}).json()
        traces = [a for a in audits if a["action"] in ("grade.contention", "grade.chain_reject")]
        print(f"[race] 败阵只痕 {len(traces)} 条（期望 ≥ {RACERS - 1}）")
        if len(traces) < RACERS - 1:
            failures.append(f"败阵只痕 {len(traces)} < {RACERS - 1}")

    if failures:
        for f in failures:
            print(f"FAIL {f}")
        return 1
    print("PASS race_bug_dash_shadow：一跑次升正，败方只痕，证册不动，总览恰增一。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
