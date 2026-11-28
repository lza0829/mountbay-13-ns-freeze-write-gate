#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assert_freeze_delta0.py —— 名空间冻结写闸自动化核证。

用法：
    python3 assert_freeze_delta0.py [--base http://127.0.0.1:12200] [--轮数 10]

覆盖（每条失败都以非零码退出，中文断言写进输出）：
1. 冻结窗已挂增量恒为 0；冻结中申请只落 fq- 队列行（件数/前缀/行类型/申请序号/冻结世代）。
2. 解冻前后水位可解释：解冻物化序单调、物化数 = 解冻前队列长、增量 = 物化数。
3. 冻结页 / 名空间册 / 载界验 三处冻结态、队列长、已挂增量同源。
4. 拒收审计与队列行分类型字段，禁止混查；拒因码枚举 FROZEN_NS。
5. 半截申请回滚后增量仍 0（非法传播被写闸挡在事务外）。
6. 解冻前偷建已挂负例必须红：冻结页 valid=False + FREEZE_LEAK，解冻 409 并留审计。
7. 解冻与申请抢锁：真并发，每轮结果可解释、冻结窗泄漏为 0。
8. 邻名空间冻结灯不串用：冻结 ns-A 不影响 ns-B。

只依赖标准库 urllib；对独立 uvicorn 实例或 docker compose 起的实例都可跑。
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

失败: list[str] = []
通过: list[str] = []


def 记(项: str, 条件: bool, 详情: str = "") -> bool:
    串 = f"{项}{('：' + 详情) if 详情 else ''}"
    (通过 if 条件 else 失败).append(串)
    print(("  ✓ " if 条件 else "  ✗ ") + 串)
    return 条件


class 口:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def 调(self, method: str, path: str, body=None):
        数据 = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        req = urllib.request.Request(
            self.base + quote(path, safe="/{}?=&"),
            data=数据,
            method=method,
            headers={"Content-Type": "application/json"} if 数据 else {},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            原 = e.read().decode("utf-8", "replace")
            try:
                return e.code, json.loads(原)
            except json.JSONDecodeError:
                return e.code, 原

    def get(self, p):
        return self.调("GET", p)

    def post(self, p, body=None):
        return self.调("POST", p, body)


def 入册(c: 口, 别名: str) -> str:
    st, ns = c.post("/演示/入册", {"别名": 别名})
    assert st == 200, (st, ns)
    return ns["名空间键"]


def 申请(c: 口, k: str, 源: str, 目标: str, 传播: str = "private"):
    return c.post("/演示/申请挂载", {"名空间键": k, "源路径": 源, "目标路径": 目标, "传播": 传播})


def 冻结页(c: 口, k: str) -> dict:
    st, p = c.get(f"/ns/freeze/{k}")
    assert st == 200, (st, p)
    return p


def 场景_队列臂(c: 口) -> None:
    print("\n[1] 冻结申请队列表世代臂：冻结窗增量 0，只落 fq- 队列")
    k = 入册(c, "核证·队列臂")
    st, m0 = 申请(c, k, "/cfx/base/src", "/cfx/base/dst")
    记("解冻态申请直接已挂", st == 200 and m0["结果"] == "已挂")
    st, fz = c.post(f"/ns/freeze/{k}")
    记("冻结落定", st == 200 and fz["冻结标志"] == 1, f"世代={fz.get('冻结世代')}")
    水位 = 冻结页(c, k)["当前已挂数"]
    队号 = []
    for i in range(3):
        st, a = 申请(c, k, f"/cfx/q{i}/src", f"/cfx/q{i}/dst")
        if not 记(f"冻结中第 {i + 1} 次申请入队", st == 200 and a.get("结果") == "已入队",
                 str(a)[:160]):
            continue
        队号.append(a["队列号"])
        记(f"队列号 fq- 前缀（{a['队列号']}）", a["队列号"].startswith("fq-"))
        记(f"申请序号={a['申请序号']} 冻结世代={a['冻结世代']}",
           a["申请序号"] == i + 1 and a["冻结世代"] == fz["冻结世代"])
    p = 冻结页(c, k)
    记("冻结窗已挂增量 = 0", p["已挂增量"] == 0, f"当前={p['当前已挂数']} 水位={p['冻结已挂水位']}")
    记("冻结灯亮", p["冻结标志"] == 1 and p["冻结灯"] == "冻结")
    记("队列长度 = 3", p["队列长度"] == 3, str(p["队列长度"]))
    记("队列行均 fq- 且行类型=申请队列",
       all(q["队列号"].startswith("fq-") and q["行类型"] == "申请队列" for q in p["队列"]))
    记("队列行仍为排队中（禁止冻结前物化）",
       all(q["状态"] == "排队中" for q in p["队列"]))
    记("冻结页 valid", p["valid"] is True, str(p["issues"]))

    st, t = c.post(f"/ns/thaw/{k}")
    记("解冻成功且灯灭", st == 200 and t.get("ok") and 冻结页(c, k)["冻结标志"] == 0)
    记("解冻物化序单调且等于申请序", t.get("物化序") == [1, 2, 3], str(t.get("物化序")))
    记("物化数 = 解冻前队列长", t.get("物化数") == 3)
    记("解冻前后水位可解释", t.get("增量") == t.get("物化数")
       and t.get("解冻已挂水位") == t.get("冻结已挂水位") + t.get("物化数"),
       f"{t.get('冻结已挂水位')}→{t.get('解冻已挂水位')}")
    p2 = 冻结页(c, k)
    记("解冻后队列长度 0", p2["队列长度"] == 0)
    记("解冻后 valid", p2["valid"] is True, str(p2["issues"]))
    st, mounts = c.get("/挂载账")
    该ns = [m for m in mounts if m["名空间键"] == k]
    物化 = [m for m in 该ns if m["来源队列号"] in 队号]
    记("物化挂载回指 fq- 来源队列号", len(物化) == 3
       and all(m["申请窗"] == "冻结窗内申请" for m in 物化))


def 场景_失败闭审计(c: 口) -> None:
    print("\n[2] 冻结窗失败闭：拒收审计与队列行分类型字段，禁止混查")
    k = 入册(c, "核证·失败闭")
    申请(c, k, "/cfx/u/src", "/cfx/u/dst")
    c.post(f"/ns/freeze/{k}")
    mid = next(m["挂载号"] for m in c.get("/挂载账")[1] if m["名空间键"] == k)
    前 = 冻结页(c, k)["已挂增量"]
    for 动作, 调用 in [
        ("冻结中卸载", lambda: c.post(f"/mnt/{mid}/umount")),
        ("冻结中改传播", lambda: c.post(f"/mnt/{mid}/prop", {"传播": "shared"})),
        ("冻结中占忙点", lambda: c.post("/演示/占忙点", {"挂载号": mid})),
    ]:
        st, r = 调用()
        记(f"{动作}失败闭 409", st == 409, str(r)[:120])
    p = 冻结页(c, k)
    记("冻结中卸载/改传播/占忙点后已挂增量仍 0", p["已挂增量"] == 前 == 0)
    记("落拒收审计 ≥3 行", p["拒收审计数"] >= 3, str(p["拒收审计数"]))
    均审计 = all(a["行类型"] == "拒收审计" for a in p["拒收审计"])
    记("拒收审计行类型全为『拒收审计』且不混入队列行", 均审计 and p["队列长度"] == 0)
    记("拒因码枚举仅 FROZEN_NS", p["拒因枚举"] == ["FROZEN_NS"],
       str(p["拒因枚举"]))
    c.post(f"/ns/thaw/{k}")


def 场景_半截回滚(c: 口) -> None:
    print("\n[3] 半截申请回滚后增量仍 0")
    k = 入册(c, "核证·半截回滚")
    申请(c, k, "/cfx/h/src", "/cfx/h/dst")
    c.post(f"/ns/freeze/{k}")
    申请(c, k, "/cfx/h-ok/src", "/cfx/h-ok/dst")
    p前 = 冻结页(c, k)
    记("冻结中合法申请已入队（前置）", p前["队列长度"] == 1, str(p前["队列长度"]))
    st, _ = 申请(c, k, "/cfx/h2/src", "/cfx/h2/dst", 传播="非法传播")
    记("冻结中非法传播被拒（400）", st == 400)
    p后 = 冻结页(c, k)
    记("半截申请回滚：队列长不变", p后["队列长度"] == p前["队列长度"] == 1,
       f"{p前['队列长度']}→{p后['队列长度']}")
    记("半截申请回滚：无半截 fq- 行", len(p后["队列"]) == len(p前["队列"]))
    记("半截申请回滚：已挂增量仍 0", p后["已挂增量"] == 0)
    c.post(f"/ns/thaw/{k}")


def 场景_泄漏负例(c: 口, 偷建) -> None:
    print("\n[4] 解冻前偷建已挂负例必须红")
    k = 入册(c, "核证·泄漏负例")
    c.post(f"/ns/freeze/{k}")
    申请(c, k, "/cfx/leak/src", "/cfx/leak/dst")
    if not 记("偷建注入可用（需直连库）", 偷建(k)):
        return
    p = 冻结页(c, k)
    记("冻结页 valid=False", p["valid"] is False)
    记("冻结页 issues 含 FREEZE_LEAK", any("FREEZE_LEAK" in s for s in p["issues"]),
       str(p["issues"]))
    记("冻结页已挂增量 ≠ 0", p["已挂增量"] != 0, str(p["已挂增量"]))
    st, v = c.get("/载界验")
    记("载界验 valid=False 且冻结问题含 FREEZE_LEAK",
       v["valid"] is False and any("FREEZE_LEAK" in s for s in v["冻结问题"]),
       str(v["冻结问题"]))
    st, t = c.post(f"/ns/thaw/{k}")
    记("解冻被拒 409", st == 409, str(t)[:160])
    p2 = 冻结页(c, k)
    记("解冻失败后冻结灯仍亮", p2["冻结标志"] == 1)
    记("队列行仍可查", p2["队列长度"] == 1)
    记("留下 FREEZE_LEAK 审计行",
       any(a["错码"] == "FREEZE_LEAK" and a["拒因码"] == "FROZEN_NS"
           for a in p2["拒收审计"]), str([(a["拒因码"], a["错码"]) for a in p2["拒收审计"]]))


def 场景_同源(c: 口) -> None:
    print("\n[5] 名空间册 / 冻结页 / 载界验 冻结态同源")
    k = 入册(c, "核证·同源")
    c.post(f"/ns/freeze/{k}")
    申请(c, k, "/cfx/s1/src", "/cfx/s1/dst")
    申请(c, k, "/cfx/s2/src", "/cfx/s2/dst")
    p = 冻结页(c, k)
    册 = next(r for r in c.get("/名空间册")[1] if r["名空间键"] == k)
    验 = c.get("/载界验")[1]
    验行 = next(r for r in 验["冻结名空间"] if r["名空间键"] == k)
    记("名空间册冻结灯与冻结页同源",
       册["冻结灯"] == p["冻结灯"] and 册["冻结灯光色"] == p["冻结灯光色"])
    记("名空间册队列长 = 冻结页队列长", 册["队列长度"] == p["队列长度"] == 2)
    记("载界验冻结行与冻结页增量一致",
       验行["已挂增量"] == p["已挂增量"] == 0 and 验行["队列长度"] == 2)
    记("载界验冻结错码 FREEZE_LEAK 中文进核证", 验["冻结错码"] == "FREEZE_LEAK")
    总 = c.get("/ns/freeze")[1]
    总行 = next(r for r in 总["行"] if r["名空间键"] == k)
    记("冻结页表格同屏灯/队列长/已挂增量",
       总行["冻结灯"] == "冻结" and 总行["队列长度"] == 2 and 总行["已挂增量"] == 0)
    c.post(f"/ns/thaw/{k}")


def 场景_邻名空间(c: 口) -> None:
    print("\n[6] 邻名空间冻结灯禁止串用")
    a = 入册(c, "核证·邻A")
    b = 入册(c, "核证·邻B")
    c.post(f"/ns/freeze/{a}")
    申请(c, a, "/cfx/a1/src", "/cfx/a1/dst")
    pA, pB = 冻结页(c, a), 冻结页(c, b)
    记("冻结 A 不影响 B 的冻结灯", pA["冻结标志"] == 1 and pB["冻结标志"] == 0)
    记("A 的申请不进 B 队列", pA["队列长度"] == 1 and pB["队列长度"] == 0)
    st, mb = 申请(c, b, "/cfx/b1/src", "/cfx/b1/dst")
    记("B 未被冻结，申请直接已挂", st == 200 and mb.get("结果") == "已挂")
    记("B 直接已挂不改 A 队列", 冻结页(c, a)["队列长度"] == 1)
    c.post(f"/ns/thaw/{a}")


def 场景_夹具(c: 口) -> None:
    """按 fixtures/13-ns-freeze-write-gate/*/scenario.json 逐步回放并断言。"""
    print("\n[8] 夹具场景回放（freeze_queue/ 与 deny_audit/）")
    根 = Path(__file__).resolve().parent
    队列夹具 = json.loads((根 / "freeze_queue" / "scenario.json").read_text(encoding="utf-8"))
    断言 = 队列夹具["断言"]
    k = ""
    队号: list[str] = []
    for 步 in 队列夹具["步骤"]:
        if 步["动作"] == "入册":
            k = 入册(c, 步["别名"])
        elif 步["动作"] == "申请":
            st, r = 申请(c, k, 步["源路径"], 步["目标路径"])
            assert st == 200, (st, r)
            if r.get("队列号"):
                队号.append(r["队列号"])
        elif 步["动作"] == "冻结":
            c.post(f"/ns/freeze/{k}")
        elif 步["动作"] == "解冻":
            st, 解 = c.post(f"/ns/thaw/{k}")
            记("夹具解冻物化序 = 断言", 解.get("物化序") == 断言["解冻物化序"],
               str(解.get("物化序")))
    p = 冻结页(c, k)
    记("夹具解冻后队列长 = 断言", p["队列长度"] == 断言["解冻后队列长度"])
    记("夹具冻结窗队列长 = 断言（解冻前 3 条）", len(队号) == 断言["解冻前队列长度"])
    记("夹具队列号均 fq- 前缀", all(x.startswith(断言["队列号前缀"]) for x in 队号), str(队号))
    记("夹具队列行类型均『申请队列』",
       all(q["行类型"] == 断言["队列行类型"] for q in p["队列"]))
    记("夹具物化挂载回指来源队列号",
       断言["物化来源队列号回指"] is True
       and all(m["来源队列号"] in 队号 for m in c.get("/挂载账")[1]
               if m["名空间键"] == k and m["申请窗"] == "冻结窗内申请"))

    对照 = json.loads((根 / "deny_audit" / "scenario.json").read_text(encoding="utf-8"))
    dk = ""
    for 步 in 对照["步骤"]:
        if 步["动作"] == "入册":
            dk = 入册(c, 步["别名"])
        elif 步["动作"] == "冻结":
            c.post(f"/ns/freeze/{dk}")
        elif 步["动作"] == "申请":
            申请(c, dk, 步["源路径"], 步["目标路径"])
    dp = 冻结页(c, dk)
    记("对照臂（拒收审计落行）不是本实现：本臂队列长 3 且审计 0",
       dp["队列长度"] == 3 and dp["拒收审计数"] == 0,
       f"队列={dp['队列长度']} 审计={dp['拒收审计数']}")
    记("两臂冻结窗已挂增量一致为 0", dp["已挂增量"] == 0)
    c.post(f"/ns/thaw/{dk}")


def 场景_抢锁(c: 口, 轮数: int) -> None:
    print(f"\n[7] 解冻与申请抢锁（真并发 {轮数} 轮）")
    全过 = True
    for i in range(轮数):
        k = 入册(c, f"核证·抢锁{i + 1}")
        st, fz = c.post(f"/ns/freeze/{k}")
        水位 = fz["冻结已挂水位"]
        结果: dict = {}
        错误: list[str] = []

        def 甲():
            try:
                结果["申请"] = 申请(c, k, "/cfx/r/src", "/cfx/r/dst")
            except BaseException as e:  # noqa: BLE001
                错误.append(f"申请:{e!r}")

        def 乙():
            try:
                结果["解冻"] = c.post(f"/ns/thaw/{k}")
            except BaseException as e:  # noqa: BLE001
                错误.append(f"解冻:{e!r}")

        ts = [threading.Thread(target=甲), threading.Thread(target=乙)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(timeout=40)
        p = 冻结页(c, k)
        增量 = p["当前已挂数"] - 水位
        本轮 = (
            not 错误
            and 结果.get("解冻", (0, {}))[0] == 200
            and p["冻结标志"] == 0
            and p["队列长度"] == 0
            and 增量 == 1
            and p["valid"] is True
        )
        st_a, a = 结果.get("申请", (0, {}))
        本轮 = 本轮 and st_a == 200 and a.get("结果") in ("已入队", "已挂")
        全过 = 全过 and 本轮
        if not 本轮:
            print(f"    第 {i + 1} 轮失败：错误={错误} 申请={结果.get('申请')} 页={p}")
    记(f"{轮数} 轮抢锁结果均可解释且冻结窗泄漏 0", 全过)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:12200")
    ap.add_argument("--轮数", type=int, default=10)
    ap.add_argument("--偷建", action="store_true",
                    help="直连 SQLite 注入偷建已挂，跑 FREEZE_LEAK 负例（需与后端同库路径）")
    ap.add_argument("--库路径", default="",
                    help="配合 --偷建：载界.db 路径")
    a = ap.parse_args()
    c = 口(a.base)

    def 偷建(k: str) -> bool:
        if not a.偷建:
            print("    （未传 --偷建，负例跳过注入，仅验证正常路径）")
            return False
        import sqlite3
        from datetime import datetime, timezone
        try:
            con = sqlite3.connect(a.库路径)
            con.execute(
                "INSERT INTO 挂载账(挂载号,名空间键,源路径,目标路径,状态,申请时)"
                " VALUES(?,?,?,?, '已挂', ?)",
                ("mnt-leak-" + k[-6:], k, "/cfx/leak/bypass", "/cfx/leak/bypass",
                 datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
            )
            con.commit()
            con.close()
            return True
        except BaseException as e:  # noqa: BLE001
            print("    注入失败：", e)
            return False

    print(f"核证目标 {a.base}")
    场景_队列臂(c)
    场景_失败闭审计(c)
    场景_半截回滚(c)
    场景_泄漏负例(c, 偷建)
    场景_夹具(c)
    场景_同源(c)
    场景_邻名空间(c)
    场景_抢锁(c, a.轮数)

    print("\n" + "=" * 60)
    print(f"通过 {len(通过)} 项，失败 {len(失败)} 项")
    if 失败:
        print("失败清单：")
        for x in 失败:
            print("  - " + x)
        return 1
    print("FREEZE OK：冻结灯、fq- 队列长、已挂增量 0 断言全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
