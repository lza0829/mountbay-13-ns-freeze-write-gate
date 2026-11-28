#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""race_thaw_apply.py —— 解冻与申请抢锁单独脚本（必测）。

对同一名空间真并发：线程甲申请挂载、线程乙解冻，重复 N 轮。每轮只接受两种可解释结果：

* 申请先胜：申请落 fq- 队列行 → 解冻按序物化该行，最终已挂增量恰好 1，队列长 0；
* 解冻先胜：解冻清标志 → 申请直接已挂（来源队列号为空），最终已挂增量恰好 1，队列长 0。

任何「冻结窗内已挂增量非零」「队列行残留」「两笔都成/都不成」都判红。

用法：
    python3 race_thaw_apply.py [--base http://127.0.0.1:12200] [--轮数 24]
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import urllib.error
import urllib.request
from urllib.parse import quote


class 口:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def 调(self, method, path, body=None):
        数据 = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        req = urllib.request.Request(
            self.base + quote(path, safe="/{}?=&"), data=数据, method=method,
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

    def post(self, p, b=None):
        return self.调("POST", p, b)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:12200")
    ap.add_argument("--轮数", type=int, default=24)
    a = ap.parse_args()
    c = 口(a.base)
    红: list[str] = []

    for i in range(a.轮数):
        别名 = f"抢锁脚本-{i + 1}"
        st, ns = c.post("/演示/入册", {"别名": 别名})
        if st != 200:
            print(f"第 {i + 1} 轮入册失败：{st} {ns}")
            return 2
        k = ns["名空间键"]
        st, fz = c.post(f"/ns/freeze/{k}")
        水位 = fz["冻结已挂水位"]

        甲结果: dict = {}
        乙结果: dict = {}
        异常: list[str] = []

        def 甲():
            try:
                甲结果["值"] = c.post(
                    "/演示/申请挂载",
                    {"名空间键": k, "源路径": "/race/src", "目标路径": "/race/dst"},
                )
            except BaseException as e:  # noqa: BLE001
                异常.append(f"申请 {e!r}")

        def 乙():
            try:
                乙结果["值"] = c.post(f"/ns/thaw/{k}")
            except BaseException as e:  # noqa: BLE001
                异常.append(f"解冻 {e!r}")

        ts = [threading.Thread(target=甲), threading.Thread(target=乙)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(timeout=40)

        st_a, ares = 甲结果.get("值", (0, {}))
        st_t, tres = 乙结果.get("值", (0, {}))
        页 = c.get(f"/ns/freeze/{k}")[1]
        增量 = 页["当前已挂数"] - 水位
        排队 = [q for q in 页["队列"] if q["状态"] == "排队中"]
        物化 = [q for q in 页["队列"] if q["状态"] == "已物化"]

        本轮问题 = []
        形态 = ""
        if 异常:
            本轮问题.append(f"线程异常 {异常}")
        if st_t != 200 or not tres.get("ok"):
            本轮问题.append(f"解冻未成功 {st_t} {tres}")
        if 页["冻结标志"] != 0:
            本轮问题.append("解冻后冻结灯仍亮")
        if 排队:
            本轮问题.append(f"解冻后仍有排队中队列行 {[q['队列号'] for q in 排队]}")
        if 增量 != 1:
            本轮问题.append(f"最终已挂增量={增量}（应为 1）")
        if 页["valid"] is not True:
            本轮问题.append(f"冻结页 valid=False {页['issues']}")
        if st_a != 200:
            本轮问题.append(f"申请未成功 {st_a} {ares}")
        elif ares.get("结果") == "已入队":
            if not (len(物化) == 1 and 物化[0]["队列号"] == ares.get("队列号")
                    and 物化[0]["物化挂载号"]):
                本轮问题.append("申请先胜但 fq- 行未按序物化回指")
            形态 = f"申请先胜→物化 {ares.get('队列号')}"
        elif ares.get("结果") == "已挂":
            if 物化:
                本轮问题.append("解冻先胜却出现物化队列行")
            挂 = ares.get("挂载账") or {}
            if 挂.get("来源队列号", "缺失") != "":
                本轮问题.append("解冻先胜的新申请来源队列号应为空")
            形态 = "解冻先胜→申请直接已挂"
        else:
            本轮问题.append(f"申请结果不可解释 {ares}")

        if 本轮问题:
            红.append(f"第 {i + 1} 轮：{'; '.join(本轮问题)}")
            print(f"✗ 第 {i + 1} 轮 {形态} {本轮问题}")
        else:
            print(f"✓ 第 {i + 1} 轮 {形态}，增量={增量}，队列长=0")

    print("=" * 60)
    if 红:
        print(f"抢锁失败 {len(红)}/{a.轮数} 轮")
        for x in 红:
            print("  - " + x)
        return 1
    print(f"抢锁全过 {a.轮数}/{a.轮数}：解冻与申请同票，冻结窗已挂增量 0。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
