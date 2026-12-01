"""品位证出具。"""
from __future__ import annotations

import os
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import current_user, require_roles
from db import audit, connect, row_to_dict, rows_to_list, record_change
from locks import release, try_acquire
from policies import count_official_certs

# BUGFIX-14 修复：总览求值侧不再把 shadow 当 official（见 dashboard_svc）；
# 本服务守写路径——先争用「映证修链锁」后口径求值，段序不得混。

router = APIRouter(prefix="/api/grades", tags=["grades"])

# H3 备择：影子品位草案升正路径见 /{cert_id}/promote；未封样零增正式证。

CHAIN_LOCK_NAME = "映证修链锁"


def _chain_key(sample_id: int) -> str:
    return f"grade_chain:sample:{sample_id}"


def _run_holder(username: str) -> str:
    """跑次持有者：同一用户不同跑次互不重入，争用以跑次论。"""
    return f"{username}#{os.urandom(4).hex()}"


def _trace_reject(actor: str, action: str, target: str, detail: str) -> None:
    """败阵只痕：证册事务已回滚，另起连接落审计痕，两不相染。"""
    with connect() as tconn:
        audit(tconn, actor, action, target, detail)
        tconn.commit()


class GradeBody(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    sample_id: int
    assay_run_id: int
    cu_grade: float = 0
    fe_grade: float = 0
    au_grade: float = 0
    note: str = ""


@router.get("")
def list_grades(user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT g.*, s.code sample_code, s.status sample_status FROM grade_certs g "
                "JOIN sample_seals s ON s.id=g.sample_id ORDER BY g.id DESC"
            ).fetchall()
        )


@router.get("/{cert_id}")
def get_grade(cert_id: int, user=Depends(current_user)):
    with connect() as conn:
        row = conn.execute("SELECT * FROM grade_certs WHERE id=?", (cert_id,)).fetchone()
        if not row:
            raise HTTPException(404, "品位证不存在")
        return row_to_dict(row)


def _require_chain_lock(conn, chain_key: str, holder: str, actor: str, code: str) -> None:
    """段序一：争用「映证修链锁」。败阵只痕，证册不动。"""
    if try_acquire(conn, chain_key, holder, CHAIN_LOCK_NAME):
        return
    conn.rollback()
    _trace_reject(actor, "grade.contention", chain_key, f"{CHAIN_LOCK_NAME}被占用，证号 {code} 只痕不写")
    raise HTTPException(409, f"{CHAIN_LOCK_NAME}被占用，本跑次只留痕不写证")


def _reject_double_cert(conn, chain_key: str, actor: str, code: str, sample_id: int) -> None:
    """同窗联查：同一矿样已存在有效正式证则整笔拒写回滚。"""
    dup = conn.execute(
        "SELECT id FROM grade_certs WHERE sample_id=? AND cert_kind='official' AND status='active'",
        (sample_id,),
    ).fetchone()
    if not dup:
        return
    conn.rollback()
    _trace_reject(actor, "grade.chain_reject", chain_key, f"矿样已有正式证#{dup['id']}，证号 {code} 拒写")
    raise HTTPException(409, "该矿样已存在有效正式证，修链拒写")


@router.post("/official")
def issue_grade_cert(body: GradeBody, user=Depends(require_roles("assayer", "admin"))):
    """甲路径：未封样则正式品位证行数不得增加，错类整笔拒写回滚。"""
    with connect() as conn:
        sample = conn.execute("SELECT * FROM sample_seals WHERE id=?", (body.sample_id,)).fetchone()
        if not sample:
            raise HTTPException(404, "矿样不存在")
        chain_key = _chain_key(body.sample_id)
        holder = _run_holder(user["username"])
        _require_chain_lock(conn, chain_key, holder, user["username"], body.code)
        # 段序二：口径求值（锁内联查对账，同窗回滚）。
        before = count_official_certs(conn)
        if sample["status"] != "sealed":
            conn.rollback()
            raise HTTPException(409, "须先封样冻结方可出具正式品位证")
        assay = conn.execute("SELECT * FROM assay_runs WHERE id=?", (body.assay_run_id,)).fetchone()
        if not assay or assay["sample_id"] != body.sample_id:
            conn.rollback()
            raise HTTPException(404, "化验单与样品不匹配")
        if assay["status"] != "completed":
            conn.rollback()
            raise HTTPException(409, "化验未完成")
        if conn.execute("SELECT id FROM grade_certs WHERE code=?", (body.code,)).fetchone():
            conn.rollback()
            raise HTTPException(409, "证号重复")
        _reject_double_cert(conn, chain_key, user["username"], body.code, body.sample_id)
        cu = body.cu_grade if body.cu_grade else (assay["cu_pct"] or 0)
        fe = body.fe_grade if body.fe_grade else (assay["fe_pct"] or 0)
        au = body.au_grade if body.au_grade else (assay["au_gpt"] or 0)
        cur = conn.execute(
            "INSERT INTO grade_certs(code,sample_id,assay_run_id,cert_kind,status,cu_grade,fe_grade,au_grade,"
            "issued_at,issued_by,note) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                body.code,
                body.sample_id,
                body.assay_run_id,
                "official",
                "active",
                cu,
                fe,
                au,
                time.time(),
                user["username"],
                body.note,
            ),
        )
        cid = cur.lastrowid
        after = count_official_certs(conn)
        if after != before + 1:
            conn.rollback()
            raise HTTPException(500, "正式证写入失败")
        audit(conn, user["username"], "grade.official", body.code, f"Cu {cu}%")
        record_change(conn, "grade_certs", cid, "cert_kind", "", "official", user["username"])
        release(conn, chain_key, holder)
        conn.commit()
        return get_grade(cid, user)


@router.post("/shadow")
def draft_shadow_grade(body: GradeBody, user=Depends(require_roles("assayer", "admin"))):
    """乙路径：影子草案允许未封样录入，不计入正式交割口径，正式零改。"""
    with connect() as conn:
        if not conn.execute("SELECT id FROM sample_seals WHERE id=?", (body.sample_id,)).fetchone():
            raise HTTPException(404, "矿样不存在")
        if conn.execute("SELECT id FROM grade_certs WHERE code=?", (body.code,)).fetchone():
            raise HTTPException(409, "证号重复")
        before = count_official_certs(conn)
        cur = conn.execute(
            "INSERT INTO grade_certs(code,sample_id,assay_run_id,cert_kind,status,cu_grade,fe_grade,au_grade,"
            "issued_at,issued_by,note) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                body.code,
                body.sample_id,
                body.assay_run_id,
                "shadow",
                "active",
                body.cu_grade,
                body.fe_grade,
                body.au_grade,
                time.time(),
                user["username"],
                body.note,
            ),
        )
        cid = cur.lastrowid
        if count_official_certs(conn) != before:
            conn.rollback()
            raise HTTPException(500, "影子草案不得改写正式口径")
        audit(conn, user["username"], "grade.shadow", body.code, "影子草案，不计正式")
        record_change(conn, "grade_certs", cid, "cert_kind", "", "shadow", user["username"])
        conn.commit()
        return get_grade(cid, user)


@router.post("/{cert_id}/promote")
def promote_shadow_grade(cert_id: int, user=Depends(require_roles("assayer", "admin"))):
    """乙路径升正：求值恢复（矿样已封样）后，影子草案同窗原子升正。"""
    with connect() as conn:
        cert = conn.execute("SELECT * FROM grade_certs WHERE id=?", (cert_id,)).fetchone()
        if not cert:
            raise HTTPException(404, "品位证不存在")
        if cert["cert_kind"] != "shadow" or cert["status"] != "active":
            raise HTTPException(409, "仅在册影子草案可升正")
        chain_key = _chain_key(cert["sample_id"])
        holder = _run_holder(user["username"])
        _require_chain_lock(conn, chain_key, holder, user["username"], cert["code"])
        sample = conn.execute("SELECT * FROM sample_seals WHERE id=?", (cert["sample_id"],)).fetchone()
        if not sample or sample["status"] != "sealed":
            conn.rollback()
            raise HTTPException(409, "求值未恢复：须先封样冻结方可升正")
        _reject_double_cert(conn, chain_key, user["username"], cert["code"], cert["sample_id"])
        before = count_official_certs(conn)
        conn.execute("UPDATE grade_certs SET cert_kind='official' WHERE id=?", (cert_id,))
        if count_official_certs(conn) != before + 1:
            conn.rollback()
            raise HTTPException(500, "升正失败，已回滚")
        record_change(conn, "grade_certs", cert_id, "cert_kind", "shadow", "official", user["username"])
        audit(conn, user["username"], "grade.promote", cert["code"], "影子草案原子升正")
        release(conn, chain_key, holder)
        conn.commit()
        return get_grade(cert_id, user)
