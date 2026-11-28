import os
import sqlite3
from pathlib import Path

数据目录 = Path(os.environ.get("数据目录", Path(__file__).resolve().parent.parent / "data"))
预置目录 = Path(
    os.environ.get("预置目录")
    or (Path(__file__).resolve().parent.parent.parent / "fixtures")
)
库路径 = 数据目录 / "载界.db"


def 连接(超时: float = 5.0) -> sqlite3.Connection:
    """独立连接。

    冻结写闸要求「冻结开关与申请写闸同票」：所有写路径显式 ``BEGIN IMMEDIATE``，
    由 SQLite 的单写者锁充当同一张票。``isolation_level=None`` 让事务边界完全显式。
    """
    数据目录.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(库路径, timeout=超时, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.execute(f"PRAGMA busy_timeout = {int(max(超时, 0.05) * 1000)}")
    return c
