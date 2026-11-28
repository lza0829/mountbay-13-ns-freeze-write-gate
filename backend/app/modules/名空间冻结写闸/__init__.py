# -*- coding: utf-8 -*-
"""名空间冻结写闸：冻结申请队列表世代臂。

钉定的物化臂：**冻结申请队列表世代臂**。

语义（定死）：
* 冻结标志 ``名空间冻结.冻结标志=1`` 与申请写闸同票——所有判定与写入在同一个
  ``BEGIN IMMEDIATE`` 事务里完成，谁先拿到写锁谁作数，不会出现「灯亮着账却冒出新已挂」。
* 冻结中申请：只写 ``冻结申请队列`` 中 ``fq-`` 前缀、``行类型='申请队列'`` 的可查队列行，
  **禁止物化已挂**；冻结窗内该名空间已挂增量恒为 0。
* 冻结窗内其他写（卸载 / 改传播 / 占忙点）失败闭：写 ``冻结拒收审计`` 行
  （行类型='拒收审计'，拒因码枚举只有 ``FROZEN_NS``），不建已挂、不建队列行、不改挂载态。
* 解冻（thaw）同票：清标志 → 按 ``申请序号`` 单调物化该冻结世代的队列行 → 关闸。
  物化成功写已挂账并核销队列行（状态='已物化'）；任一异常整笔回滚并留审计，队列行保持可查。
* 冻结窗内若出现已挂增量（外部偷建），解冻拒绝并落审计，错码 ``FREEZE_LEAK``。

两臂可区分：
* 本臂：冻结中已挂增量 0，``冻结申请队列`` 有 ``fq-`` 行，``冻结拒收审计`` 只有失败闭行；
* 拒收审计臂（未采用）：冻结中已挂增量 0，``冻结拒收审计`` 每次申请一行，``冻结申请队列`` 无申请行。
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone

from app.db import 连接

错码_冻结泄漏 = "FREEZE_LEAK"
拒因_冻结名空间 = "FROZEN_NS"
拒因枚举 = (拒因_冻结名空间,)
队列号前缀 = "fq-"
合法传播 = ("private", "shared", "slave")
本臂 = "冻结申请队列表世代臂"


def 此刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 新键(前缀: str) -> str:
    return 前缀 + uuid.uuid4().hex[:12]


def _行(r) -> dict | None:
    return dict(r) if r is not None else None


def _已挂数(c, 名空间键: str) -> int:
    return c.execute(
        "SELECT COUNT(*) n FROM 挂载账 WHERE 名空间键=? AND 状态='已挂'", (名空间键,)
    ).fetchone()["n"]


def _冻结行(c, 名空间键: str):
    return c.execute("SELECT * FROM 名空间冻结 WHERE 名空间键=?", (名空间键,)).fetchone()


def _确保冻结行(c, 名空间键: str):
    """在调用方事务内保证存在冻结开关行；关闸入册时水位锚成当前已挂数。"""
    r = _冻结行(c, 名空间键)
    if r is None:
        已挂 = _已挂数(c, 名空间键)
        c.execute(
            "INSERT OR IGNORE INTO 名空间冻结(名空间键,冻结标志,冻结世代,冻结已挂水位,解冻已挂水位)"
            " VALUES (?,0,0,?,?)",
            (名空间键, 已挂, 已挂),
        )
        r = _冻结行(c, 名空间键)
    return r


def _队列长(c, 名空间键: str, 世代: int | None = None) -> int:
    sql = (
        "SELECT COUNT(*) n FROM 冻结申请队列"
        " WHERE 名空间键=? AND 行类型='申请队列' AND 状态='排队中'"
    )
    参数: list = [名空间键]
    if 世代 is not None:
        sql += " AND 冻结世代=?"
        参数.append(世代)
    return c.execute(sql, 参数).fetchone()["n"]


def _审计(c, 名空间键: str, 拒因码: str, 世代: int, 请求: dict,
          备注: str = "", 错码: str = "") -> str:
    if 拒因码 not in 拒因枚举:
        raise ValueError(f"拒因码须为枚举 {拒因枚举}")
    审计号 = 新键("fa-")
    c.execute(
        "INSERT INTO 冻结拒收审计(审计号,行类型,名空间键,拒因码,错码,冻结世代,请求摘要,记录时)"
        " VALUES (?, '拒收审计', ?, ?, ?, ?, ?, ?)",
        (
            审计号, 名空间键, 拒因码, 错码, 世代,
            json.dumps({**请求, "备注": 备注}, ensure_ascii=False, sort_keys=True),
            此刻(),
        ),
    )
    return 审计号


# ---------------------------------------------------------------- 冻结 / 解冻


def 冻结名空间(名空间键: str, 说明: str = "") -> dict:
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            ns = c.execute("SELECT * FROM 名空间册 WHERE 名空间键=?", (名空间键,)).fetchone()
            if ns is None:
                raise KeyError("名空间不存在")
            f = _确保冻结行(c, 名空间键)
            if f["冻结标志"]:
                c.commit()
                return {"ok": True, "名空间键": 名空间键, "冻结标志": 1,
                        "冻结世代": int(f["冻结世代"]), "重复冻结": True,
                        "冻结已挂水位": int(f["冻结已挂水位"]), "冻结页说明": 说明}
            水位 = _已挂数(c, 名空间键)
            世代 = int(f["冻结世代"]) + 1
            c.execute(
                "UPDATE 名空间冻结 SET 冻结标志=1, 冻结世代=?, 冻结已挂水位=?, 冻结时=?, 解冻时=''"
                " WHERE 名空间键=?",
                (世代, 水位, 此刻(), 名空间键),
            )
            # 同票复核：冻结灯与本事务写入同一张票，确认灯已亮再放行。
            复核 = _冻结行(c, 名空间键)
            if not 复核 or not int(复核["冻结标志"]) or int(复核["冻结世代"]) != 世代:
                c.rollback()
                raise RuntimeError("冻结开关未与写闸同票落定")
            c.commit()
            return {"ok": True, "名空间键": 名空间键, "冻结标志": 1, "冻结世代": 世代,
                    "冻结已挂水位": 水位, "重复冻结": False, "冻结页说明": 说明}
        except BaseException:
            c.rollback()
            raise


def 解冻名空间(名空间键: str) -> dict:
    """解冻同票：清标志 → 按申请序号单调物化队列 → 关闸。失败整笔回滚并留审计。"""
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            ns = c.execute("SELECT * FROM 名空间册 WHERE 名空间键=?", (名空间键,)).fetchone()
            if ns is None:
                raise KeyError("名空间不存在")
            f = _冻结行(c, 名空间键)
            if f is None or not int(f["冻结标志"]):
                raise ValueError("名空间未处于冻结")
            世代 = int(f["冻结世代"])
            冻结前水位 = int(f["冻结已挂水位"])

            # 负例闸：冻结窗内若冒出新已挂，拒绝解冻并留审计（FREEZE_LEAK）。
            窗内已挂 = _已挂数(c, 名空间键)
            if 窗内已挂 != 冻结前水位:
                审计号 = _审计(
                    c, 名空间键, 拒因_冻结名空间, 世代,
                    {"动作": "解冻", "冻结已挂水位": 冻结前水位, "当前已挂": 窗内已挂},
                    "冻结窗内已挂增量非零，解冻失败闭", 错码=错码_冻结泄漏,
                )
                c.commit()
                raise RuntimeError(json.dumps({
                    "error": 错码_冻结泄漏,
                    "说明": "冻结窗内已挂增量非零，禁止解冻",
                    "名空间键": 名空间键,
                    "审计号": 审计号,
                    "冻结已挂水位": 冻结前水位,
                    "当前已挂": 窗内已挂,
                }, ensure_ascii=False))

            队列 = c.execute(
                "SELECT * FROM 冻结申请队列"
                " WHERE 名空间键=? AND 行类型='申请队列' AND 状态='排队中' AND 冻结世代=?"
                " ORDER BY 申请序号 ASC, 入队时 ASC",
                (名空间键, 世代),
            ).fetchall()
            序: list[int] = []
            物化号: list[str] = []
            上序 = 0
            for q in 队列:
                序_ = int(q["申请序号"])
                if 序_ <= 上序:  # 申请序号必须严格单调，否则整笔回滚
                    raise ValueError(f"队列申请序号非单调：{上序} → {序_}")
                上序 = 序_
                r = c.execute(
                    "SELECT * FROM 冻结申请队列 WHERE 队列号=? AND 状态='排队中'", (q["队列号"],)
                ).fetchone()
                if r is None:  # 并发消费兜底：已被别处核销则跳过，不再物化
                    continue
                挂载号 = 新键("mnt-")
                c.execute(
                    """INSERT INTO 挂载账
                       (挂载号,名空间键,源路径,目标路径,模式,传播,状态,只读,申请时,卸载时,说明,
                        来源队列号,申请窗,冻结世代)
                       VALUES (?,?,?,?,?,?, '已挂', ?, ?, '', ?, ?, '冻结窗内申请', ?)""",
                    (
                        挂载号, 名空间键, r["源路径"], r["目标路径"], r["模式"], r["传播"],
                        int(r["只读"]), 此刻(), f"解冻物化 {r['队列号']}", r["队列号"], 世代,
                    ),
                )
                c.execute(
                    "UPDATE 冻结申请队列 SET 状态='已物化', 物化时=?, 物化挂载号=? WHERE 队列号=?",
                    (此刻(), 挂载号, r["队列号"]),
                )
                序.append(序_)
                物化号.append(挂载号)

            解冻后 = _已挂数(c, 名空间键)
            c.execute(
                "UPDATE 名空间冻结 SET 冻结标志=0, 解冻已挂水位=?, 解冻时=?, 最近解冻物化序=?"
                " WHERE 名空间键=?",
                (解冻后, 此刻(), ",".join(str(x) for x in 序), 名空间键),
            )
            c.commit()
            return {
                "ok": True,
                "名空间键": 名空间键,
                "冻结标志": 0,
                "冻结世代": 世代,
                "物化数": len(物化号),
                "物化序": 序,
                "物化挂载号": 物化号,
                "冻结已挂水位": 冻结前水位,
                "解冻已挂水位": 解冻后,
                "增量": 解冻后 - 冻结前水位,
            }
        except BaseException:
            c.rollback()
            raise


# ---------------------------------------------------------------- 申请写闸


def _校验请求(源路径: str, 目标路径: str, 传播: str) -> None:
    if not 源路径 or not 目标路径:
        raise ValueError("源路径与目标路径不得为空")
    if 传播 not in 合法传播:
        raise ValueError("传播须为 private|shared|slave")


def 申请挂载(名空间键: str, 源路径: str, 目标路径: str, 模式: str = "bind",
             传播: str = "private", 只读: bool = False) -> dict:
    """申请口统一写闸。冻结中只入队（fq-），解冻后直接已挂；半截申请整笔回滚。"""
    _校验请求(源路径, 目标路径, 传播)
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            ns = c.execute("SELECT * FROM 名空间册 WHERE 名空间键=?", (名空间键,)).fetchone()
            if ns is None:
                raise KeyError("名空间不存在")
            f = _确保冻结行(c, 名空间键)
            if int(f["冻结标志"]):
                # 冻结中：只入队，绝不写挂载账。
                世代 = int(f["冻结世代"])
                序号 = int(f["连续申请序号"]) + 1
                c.execute(
                    "UPDATE 名空间冻结 SET 连续申请序号=? WHERE 名空间键=?", (序号, 名空间键)
                )
                队列号 = 队列号前缀 + uuid.uuid4().hex[:12]
                c.execute(
                    """INSERT INTO 冻结申请队列
                       (队列号,行类型,名空间键,申请序号,冻结世代,源路径,目标路径,模式,传播,只读,
                        状态,入队时)
                       VALUES (?, '申请队列', ?, ?, ?, ?, ?, ?, ?, ?, '排队中', ?)""",
                    (队列号, 名空间键, 序号, 世代, 源路径, 目标路径, 模式, 传播,
                     1 if 只读 else 0, 此刻()),
                )
                # 同票复核：冻结标志仍为真、世代未漂移，才允许只入队。
                复核 = _冻结行(c, 名空间键)
                if not 复核 or not int(复核["冻结标志"]) or int(复核["冻结世代"]) != 世代:
                    c.rollback()
                    raise RuntimeError(错码_冻结泄漏 + ": 写闸世代漂移")
                c.commit()
                return {
                    "结果": "已入队",
                    "错码": None,
                    "名空间键": 名空间键,
                    "队列号": 队列号,
                    "申请序号": 序号,
                    "冻结世代": 世代,
                    "队列状态": "排队中",
                    "已挂增量": 0,
                }
            # 解冻态：直接物化已挂，并记录关闸世代。
            挂载号 = 新键("mnt-")
            c.execute(
                """INSERT INTO 挂载账
                   (挂载号,名空间键,源路径,目标路径,模式,传播,状态,只读,申请时,卸载时,说明,
                    来源队列号,申请窗,冻结世代)
                   VALUES (?,?,?,?,?,?, '已挂', ?, ?, '', '', '', '解冻后', ?)""",
                (挂载号, 名空间键, 源路径, 目标路径, 模式, 传播,
                 1 if 只读 else 0, 此刻(), int(f["冻结世代"])),
            )
            c.commit()
            r = c.execute("SELECT * FROM 挂载账 WHERE 挂载号=?", (挂载号,)).fetchone()
            return {"结果": "已挂", "错码": None, "挂载账": _行(r), "已挂增量": 1}
        except BaseException:
            c.rollback()
            raise


def 冻结态拒写(c, 名空间键: str, 动作: str, 请求: dict) -> dict | None:
    """在调用方 BEGIN IMMEDIATE 事务内调用：冻结中失败闭并留拒收审计。"""
    f = _确保冻结行(c, 名空间键)
    if not int(f["冻结标志"]):
        return None
    审计号 = _审计(
        c, 名空间键, 拒因_冻结名空间, int(f["冻结世代"]),
        {"动作": 动作, **请求}, f"冻结中{动作}失败闭，不建已挂不建队列",
    )
    return {"结果": "已拒收", "错码": 拒因_冻结名空间, "动作": 动作,
            "名空间键": 名空间键, "审计号": 审计号, "已挂增量": 0}


# ---------------------------------------------------------------- 冻结页聚合


def 名空间冻结摘要(c, 名空间键: str) -> dict:
    """名空间册与冻结页同源：冻结灯颜色、队列长、已挂增量。"""
    f = _冻结行(c, 名空间键)
    冻结标志 = int(f["冻结标志"]) if f else 0
    世代 = int(f["冻结世代"]) if f else 0
    水位 = int(f["冻结已挂水位"]) if f else _已挂数(c, 名空间键)
    已挂 = _已挂数(c, 名空间键)
    队列长度 = _队列长(c, 名空间键, 世代 if 冻结标志 else None)
    增量 = (已挂 - 水位) if 冻结标志 else 0
    return {
        "冻结标志": 冻结标志,
        "冻结灯": "冻结" if 冻结标志 else "放行",
        "冻结灯光色": "var(--bad)" if 冻结标志 else "var(--ok)",
        "冻结世代": 世代,
        "冻结已挂水位": 水位,
        "当前已挂数": 已挂,
        "已挂增量": 增量,
        "队列长度": 队列长度,
    }


def 冻结页(名空间键: str) -> dict:
    """GET /ns/freeze/{名空间键}：冻结态、队列长、已挂增量、valid 同源一份账。"""
    with 连接() as c:
        ns = c.execute("SELECT * FROM 名空间册 WHERE 名空间键=?", (名空间键,)).fetchone()
        if ns is None:
            raise KeyError("名空间不存在")
        f = _确保冻结行(c, 名空间键)
        摘要 = 名空间冻结摘要(c, 名空间键)
        队列 = c.execute(
            "SELECT * FROM 冻结申请队列 WHERE 名空间键=? AND 行类型='申请队列'"
            " ORDER BY 申请序号 ASC, 入队时 ASC",
            (名空间键,),
        ).fetchall()
        审计 = c.execute(
            "SELECT * FROM 冻结拒收审计 WHERE 名空间键=? ORDER BY 记录时 ASC", (名空间键,)
        ).fetchall()
    冻结标志 = int(f["冻结标志"])
    排队中 = [dict(r) for r in 队列 if r["状态"] == "排队中"]
    问题: list[str] = []
    if 冻结标志 and 摘要["已挂增量"] != 0:
        问题.append(f"{错码_冻结泄漏}: 冻结中已挂增量={摘要['已挂增量']}")
    for r in 排队中:
        if 冻结标志 and int(r["冻结世代"]) != int(f["冻结世代"]):
            问题.append(f"{r['队列号']} 冻结世代与当前冻结世代不符")
    if 冻结标志 and any(r["状态"] == "已物化" for r in 队列):
        问题.append("冻结窗内存在已物化队列行")
    return {
        "名空间键": 名空间键,
        "别名": ns["别名"],
        **摘要,
        "冻结时": f["冻结时"],
        "解冻时": f["解冻时"],
        "解冻已挂水位": int(f["解冻已挂水位"]),
        "冻结窗已挂增量": 摘要["已挂增量"] if 冻结标志 else 0,
        "队列长度": len(排队中),
        "冻结队列长": len(排队中),
        "历史队列长度": len(队列),
        "队列": [dict(r) for r in 队列],
        "拒收审计": [dict(r) for r in 审计],
        "拒收审计数": len(审计),
        "拒因枚举": list(拒因枚举),
        "物化臂": 本臂,
        "最近解冻物化序": f["最近解冻物化序"],
        "valid": not 问题,
        "issues": 问题,
        "说明": "冻结申请队列表世代臂：冻结中只入 fq- 队列，解冻按申请序号单调物化。"
        if 冻结标志 or 队列 else "无冻结窗记录",
    }


def 载界验冻结扩展(c=None) -> dict:
    """载界验共用：冻结灯、队列长、已挂增量与 FREEZE_LEAK 中文断言。"""
    自建 = c is None
    if 自建:
        c = 连接()
    try:
        ns_list = [dict(r) for r in c.execute("SELECT * FROM 名空间册").fetchall()]
        rows = []
        问题: list[str] = []
        for ns in ns_list:
            k = ns["名空间键"]
            摘要 = 名空间冻结摘要(c, k)
            f = _冻结行(c, k)
            if f is not None and int(f["冻结标志"]) and 摘要["已挂增量"] != 0:
                问题.append(
                    f"{k} 冻结灯亮但已挂增量={摘要['已挂增量']}（{错码_冻结泄漏}）"
                )
            rows.append({"名空间键": k, "别名": ns["别名"], **摘要})
        return {"冻结名空间": rows, "冻结问题": 问题, "冻结通过": not 问题, "物化臂": 本臂}
    finally:
        if 自建:
            c.close()


# ---------------------------------------------------------------- 抢锁自检


def _建临时名空间(别名: str) -> str:
    键 = "ns-race-" + uuid.uuid4().hex[:10]
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute(
            "INSERT INTO 名空间册(名空间键,别名,类型,说明,入册时) VALUES (?,?,?,?,?)",
            (键, 别名, "临时", "抢锁自检临时名空间", 此刻()),
        )
        c.commit()
    return 键


def _清临时名空间(键: str) -> None:
    with 连接() as c:
        c.execute("BEGIN IMMEDIATE")
        for 表 in ("冻结申请队列", "冻结拒收审计", "名空间冻结", "挂载账"):
            c.execute(f"DELETE FROM {表} WHERE 名空间键=?", (键,))
        c.execute("DELETE FROM 名空间册 WHERE 名空间键=?", (键,))
        c.commit()


def 抢锁自检(轮数: int = 12) -> dict:
    """解冻与申请抢锁：每轮真并发同一名空间，断言两臂结果都可解释且无冻结泄漏。"""
    明细: list[dict] = []
    全过 = True
    for i in range(max(1, int(轮数))):
        键 = _建临时名空间(f"抢锁自检-{i + 1}")
        try:
            冻 = 冻结名空间(键)
            barrier = threading.Barrier(2)
            产出: dict = {}
            异常: dict = {}

            def 甲():
                try:
                    barrier.wait(timeout=10)
                    产出["申请"] = 申请挂载(键, "/race/src", "/race/dst", 传播="private")
                except BaseException as e:  # noqa: BLE001 - 自检需记录任何异常
                    异常["申请"] = repr(e)

            def 乙():
                try:
                    barrier.wait(timeout=10)
                    产出["解冻"] = 解冻名空间(键)
                except BaseException as e:  # noqa: BLE001
                    异常["解冻"] = repr(e)

            ts = [threading.Thread(target=甲), threading.Thread(target=乙)]
            for t in ts:
                t.start()
            for t in ts:
                t.join(timeout=30)

            页 = 冻结页(键)
            申请 = 产出.get("申请") or {}
            解冻 = 产出.get("解冻") or {}
            当前已挂 = 页["当前已挂数"]
            增量 = 当前已挂 - 冻["冻结已挂水位"]
            排队中 = [r for r in 页["队列"] if r["状态"] == "排队中"]
            物化 = [r for r in 页["队列"] if r["状态"] == "已物化"]
            判据: list[tuple[str, bool]] = [
                ("无线程异常", not 异常),
                ("解冻完成且灯灭", 解冻.get("ok") is True and 页["冻结标志"] == 0),
                ("解冻后无排队中队列行", not 排队中),
                ("最终已挂增量恰好 1", 增量 == 1),
                ("无 FREEZE_LEAK 问题", 页["valid"] is True),
            ]
            if 申请.get("结果") == "已入队":
                判据.append((
                    "申请先胜：fq- 行已物化且回指挂载号",
                    len(物化) == 1
                    and 物化[0]["队列号"] == 申请.get("队列号")
                    and bool(物化[0]["物化挂载号"]),
                ))
            elif 申请.get("结果") == "已挂":
                判据.append((
                    "解冻先胜：新申请直接已挂且来源队列号为空",
                    bool(申请.get("挂载账"))
                    and 申请["挂载账"]["来源队列号"] == "",
                ))
            else:
                判据.append(("申请结果可解释", False))
            本轮过 = all(ok for _, ok in 判据)
            全过 = 全过 and 本轮过
            明细.append({
                "轮": i + 1,
                "申请结果": 申请.get("结果"),
                "解冻物化数": 解冻.get("物化数"),
                "解冻物化序": 解冻.get("物化序"),
                "最终已挂增量": 增量,
                "异常": 异常,
                "判据": [{"项": n, "过": ok} for n, ok in 判据],
                "通过": 本轮过,
            })
        finally:
            _清临时名空间(键)
    return {"全过": 全过, "轮数": len(明细), "物化臂": 本臂, "明细": 明细}
