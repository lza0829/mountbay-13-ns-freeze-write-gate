from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接
from app.modules import 名空间冻结写闸 as 冻闸

api = APIRouter()


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 行(r) -> dict:
    return dict(r) if r is not None else {}


class 名空间入(BaseModel):
    别名: str = "演示名空间"
    类型: str = "主机"
    说明: str = ""


class 挂载入(BaseModel):
    名空间键: str
    源路径: str = "/demo/src"
    目标路径: str = "/mnt/demo"
    模式: str = "bind"
    传播: str = "private"
    只读: bool = False


class 传播入(BaseModel):
    传播: str = Field(description="private|shared|slave")


class 忙点入(BaseModel):
    挂载号: str
    占用说明: str = "演示占用"


@api.get("/健康")
def 健康():
    return {"ok": True, "名": "载界", "冻结物化臂": 冻闸.本臂}


@api.get("/总览")
def 总览():
    with 连接() as c:
        ns = c.execute("SELECT COUNT(*) n FROM 名空间册").fetchone()["n"]
        m = c.execute("SELECT COUNT(*) n FROM 挂载账 WHERE 状态='已挂'").fetchone()["n"]
        b = c.execute("SELECT COUNT(*) n FROM 忙点闸 WHERE 状态='占用'").fetchone()["n"]
        冻 = c.execute(
            "SELECT COUNT(*) n FROM 名空间冻结 WHERE 冻结标志=1"
        ).fetchone()["n"]
        队 = c.execute(
            "SELECT COUNT(*) n FROM 冻结申请队列 WHERE 行类型='申请队列' AND 状态='排队中'"
        ).fetchone()["n"]
    return {"名空间数": ns, "已挂数": m, "忙点数": b, "冻结名空间数": 冻, "冻结队列长": 队}


@api.get("/名空间册")
def 名空间列表():
    with 连接() as c:
        rows = c.execute("SELECT * FROM 名空间册 ORDER BY 入册时 DESC").fetchall()
        return [{**行(r), **冻闸.名空间冻结摘要(c, r["名空间键"])} for r in rows]


@api.post("/演示/入册")
def 演示入册(body: 名空间入 | None = None):
    body = body or 名空间入()
    key = "ns-" + uuid.uuid4().hex[:8]
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            c.execute(
                "INSERT INTO 名空间册(名空间键,别名,类型,说明,入册时) VALUES (?,?,?,?,?)",
                (key, body.别名, body.类型, body.说明, 此刻()),
            )
            r = c.execute("SELECT * FROM 名空间册 WHERE 名空间键=?", (key,)).fetchone()
            c.commit()
        except BaseException:
            c.rollback()
            raise
    return 行(r)


@api.get("/挂载账")
def 挂载列表():
    with 连接() as c:
        rows = c.execute("SELECT * FROM 挂载账 ORDER BY 申请时 DESC").fetchall()
    return [行(r) for r in rows]


@api.post("/演示/申请挂载")
def 申请挂载(body: 挂载入):
    """统一申请口：冻结中只入 fq- 队列，解冻后直接已挂。"""
    try:
        return 冻闸.申请挂载(
            body.名空间键, body.源路径, body.目标路径,
            body.模式, body.传播, body.只读,
        )
    except KeyError as e:
        raise HTTPException(400, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e


@api.post("/mnt/{mount_id}/prop")
def 设传播(mount_id: str, body: 传播入):
    if body.传播 not in ("private", "shared", "slave"):
        raise HTTPException(400, "传播须为 private|shared|slave")
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            r = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (mount_id,)).fetchone()
            if not r:
                raise HTTPException(404, "挂载不存在")
            if r["状态"] != "已挂":
                raise HTTPException(400, "仅已挂可改传播")
            拒 = 冻闸.冻结态拒写(c, r["名空间键"], "改传播",
                                  {"挂载号": mount_id, "传播": body.传播})
            if 拒:
                c.commit()
                raise HTTPException(409, {"错码": 拒["错码"], "审计号": 拒["审计号"],
                                          "名空间键": r["名空间键"],
                                          "说明": "冻结中改传播失败闭"})
            c.execute("UPDATE 挂载账 SET 传播=? WHERE 挂载号=?", (body.传播, mount_id))
            r = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (mount_id,)).fetchone()
            c.commit()
        except BaseException:
            c.rollback()
            raise
    return 行(r)


@api.get("/忙点闸")
def 忙点列表():
    with 连接() as c:
        rows = c.execute("SELECT * FROM 忙点闸 ORDER BY 占用时 DESC").fetchall()
    return [行(r) for r in rows]


@api.post("/演示/占忙点")
def 占忙点(body: 忙点入):
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            m = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (body.挂载号,)).fetchone()
            if not m:
                raise HTTPException(404, "挂载不存在")
            if m["状态"] != "已挂":
                raise HTTPException(400, "仅已挂可占忙点")
            拒 = 冻闸.冻结态拒写(c, m["名空间键"], "占忙点",
                                  {"挂载号": body.挂载号})
            if 拒:
                c.commit()
                raise HTTPException(409, {"错码": 拒["错码"], "审计号": 拒["审计号"],
                                          "名空间键": m["名空间键"],
                                          "说明": "冻结中占忙点失败闭"})
            bid = "busy-" + uuid.uuid4().hex[:8]
            c.execute(
                "INSERT INTO 忙点闸(忙点号,挂载号,占用说明,状态,占用时) VALUES (?,?,?,'占用',?)",
                (bid, body.挂载号, body.占用说明, 此刻()),
            )
            r = c.execute("SELECT * FROM 忙点闸 WHERE 忙点号=?", (bid,)).fetchone()
            c.commit()
        except BaseException:
            c.rollback()
            raise
    return 行(r)


@api.post("/busy/{busy_id}/release")
def 释放忙点(busy_id: str):
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            b = c.execute("SELECT * FROM 忙点闸 WHERE 忙点号=?", (busy_id,)).fetchone()
            if not b:
                raise HTTPException(404, "忙点不存在")
            if b["状态"] != "占用":
                raise HTTPException(400, "已释放")
            c.execute(
                "UPDATE 忙点闸 SET 状态='已释放', 释放时=? WHERE 忙点号=?",
                (此刻(), busy_id),
            )
            r = c.execute("SELECT * FROM 忙点闸 WHERE 忙点号=?", (busy_id,)).fetchone()
            c.commit()
        except BaseException:
            c.rollback()
            raise
    return 行(r)


@api.post("/mnt/{mount_id}/umount")
def 卸载(mount_id: str):
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            m = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (mount_id,)).fetchone()
            if not m:
                raise HTTPException(404, "挂载不存在")
            if m["状态"] != "已挂":
                raise HTTPException(400, "已非已挂")
            拒 = 冻闸.冻结态拒写(c, m["名空间键"], "卸载", {"挂载号": mount_id})
            if 拒:
                c.commit()
                raise HTTPException(409, {"错码": 拒["错码"], "审计号": 拒["审计号"],
                                          "名空间键": m["名空间键"],
                                          "说明": "冻结中卸载失败闭，已挂增量保持 0"})
            busy = c.execute(
                "SELECT COUNT(*) n FROM 忙点闸 WHERE 挂载号=? AND 状态='占用'",
                (mount_id,),
            ).fetchone()["n"]
            if busy:
                raise HTTPException(409, f"忙点占用中({busy})，拒绝卸载")
            c.execute(
                "UPDATE 挂载账 SET 状态='已卸', 卸载时=? WHERE 挂载号=?",
                (此刻(), mount_id),
            )
            r = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (mount_id,)).fetchone()
            c.commit()
        except BaseException:
            c.rollback()
            raise
    return 行(r)


# ---------------------------------------------------------------- 冻结写闸


@api.post("/ns/freeze/{ns_key}")
def 冻结(ns_key: str, 说明: str = ""):
    try:
        return 冻闸.冻结名空间(ns_key, 说明)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


@api.post("/ns/thaw/{ns_key}")
def 解冻(ns_key: str):
    try:
        return 冻闸.解冻名空间(ns_key)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e


@api.get("/ns/freeze/{ns_key}")
def 冻结页(ns_key: str):
    try:
        return 冻闸.冻结页(ns_key)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


@api.get("/ns/freeze")
def 冻结总览():
    """冻结页表格：灯 / 队列长 / 已挂增量同屏；valid 与核证同源。"""
    with 连接() as c:
        行表 = []
        for ns in c.execute("SELECT * FROM 名空间册 ORDER BY 入册时 DESC").fetchall():
            摘要 = 冻闸.名空间冻结摘要(c, ns["名空间键"])
            行表.append({
                "名空间键": ns["名空间键"],
                "别名": ns["别名"],
                **摘要,
                "valid": not (
                    摘要["冻结标志"] and 摘要["已挂增量"] != 0
                ),
            })
    return {
        "冻结物化臂": 冻闸.本臂,
        "冻结错码": 冻闸.错码_冻结泄漏,
        "拒因枚举": list(冻闸.拒因枚举),
        "行": 行表,
        "valid": all(r["valid"] for r in 行表),
    }


@api.get("/ns/freeze_check")
def 冻结核证():
    """自动化核证口：assert_freeze_delta0.py 直接消费，无需浏览器。"""
    with 连接() as c:
        return {"ok": True, **冻闸.载界验冻结扩展(c)}


@api.get("/载界验")
def 载界验():
    with 连接() as c:
        mounts = [行(r) for r in c.execute("SELECT * FROM 挂载账").fetchall()]
        busy = [行(r) for r in c.execute("SELECT * FROM 忙点闸 WHERE 状态='占用'").fetchall()]
        ns = [行(r) for r in c.execute("SELECT * FROM 名空间册").fetchall()]
        冻 = 冻闸.载界验冻结扩展(c)
    active = [m for m in mounts if m["状态"] == "已挂"]
    issues = []
    for m in active:
        if m["传播"] not in ("private", "shared", "slave"):
            issues.append(f"{m['挂载号']} 传播非法")
    issues.extend(冻["冻结问题"])
    ok = (
        len(ns) >= 1
        and len(active) + sum(1 for m in mounts if m["状态"] == "已卸") >= 1
        and not issues
        and 冻["冻结通过"]
    )
    return {
        "valid": ok,
        "名空间数": len(ns),
        "已挂数": len(active),
        "忙点数": len(busy),
        "冻结问题": 冻["冻结问题"],
        "冻结名空间": 冻["冻结名空间"],
        "冻结物化臂": 冻["物化臂"],
        "冻结错码": 冻闸.错码_冻结泄漏,
        "说明": (
            "名空间、挂载与忙点账可对上；忙点占用时卸载应被拒绝；"
            "冻结名空间已挂增量恒为 0（FREEZE_LEAK 即失败）。"
            if ok else "缺演示链路、传播非法或冻结窗发生已挂泄漏（FREEZE_LEAK）"
        ),
        "issues": issues,
    }
