#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_all.sh 的 Python 版：自起独立 uvicorn → 跑两份核证 → 关闭。

用法：python3 本地验收.py [--port 12299]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
后端 = ROOT / "backend"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=12299)
    a = ap.parse_args()
    数据 = Path(tempfile.mkdtemp(prefix="freeze-accept-"))
    env = {**os.environ, "数据目录": str(数据), "预置目录": str(ROOT / "fixtures")}
    库 = 数据 / "载界.db"
    p = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
         "--port", str(a.port)],
        cwd=str(后端), env=env,
    )
    base = f"http://127.0.0.1:{a.port}"
    try:
        就绪 = False
        for _ in range(60):
            try:
                with urllib.request.urlopen(base + "/%E5%81%A5%E5%BA%B7", timeout=1):
                    就绪 = True
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.25)
        if not 就绪:
            print("后端未就绪")
            return 2
        命令 = [
            [sys.executable, str(HERE / "assert_freeze_delta0.py"), "--base", base,
             "--偷建", "--库路径", str(库)],
            [sys.executable, str(HERE / "race_thaw_apply.py"), "--base", base, "--轮数", "24"],
        ]
        码 = 0
        for cmd in 命令:
            print("\n$", " ".join(cmd))
            r = subprocess.run(cmd)
            码 = 码 or r.returncode
        return 码
    finally:
        p.terminate()
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
        shutil.rmtree(数据, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
