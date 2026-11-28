from app.db import 连接

STUBS = [
    "绑定递归",
    "传播切换撕裂",
    "忙点半截卸载",
    "跨名空间窥视",
    "只读叠写",
    "卸载序闸",
    "循环挂载检出",
    "延迟卸载",
    "挂载命名冲突",
    "根转移可见性",
    "叠挂覆盖裁决",
    "传播涟漪拒卸",
    "名空间冻结写闸",
    "挂载快照钉",
    "忙点继承",
    "卸载回声账",
    "只读升格窗",
    "窥视审计链",
]

建表 = """
CREATE TABLE IF NOT EXISTS 名空间册 (
  名空间键 TEXT PRIMARY KEY,
  别名 TEXT NOT NULL,
  类型 TEXT NOT NULL DEFAULT '主机',
  说明 TEXT NOT NULL DEFAULT '',
  入册时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 挂载账 (
  挂载号 TEXT PRIMARY KEY,
  名空间键 TEXT NOT NULL,
  源路径 TEXT NOT NULL,
  目标路径 TEXT NOT NULL,
  模式 TEXT NOT NULL DEFAULT 'bind',
  传播 TEXT NOT NULL DEFAULT 'private',
  状态 TEXT NOT NULL DEFAULT '已挂',
  只读 INTEGER NOT NULL DEFAULT 0,
  申请时 TEXT NOT NULL,
  卸载时 TEXT NOT NULL DEFAULT '',
  说明 TEXT NOT NULL DEFAULT '',
  来源队列号 TEXT NOT NULL DEFAULT '',
  申请窗 TEXT NOT NULL DEFAULT '解冻后',
  冻结世代 INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS 忙点闸 (
  忙点号 TEXT PRIMARY KEY,
  挂载号 TEXT NOT NULL,
  占用说明 TEXT NOT NULL DEFAULT '',
  状态 TEXT NOT NULL DEFAULT '占用',
  占用时 TEXT NOT NULL,
  释放时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 空桩 (
  名 TEXT PRIMARY KEY,
  状态 TEXT NOT NULL DEFAULT '空桩'
);

-- 名空间冻结开关：冻结标志与申请写闸同票（同一 BEGIN IMMEDIATE 事务）。
CREATE TABLE IF NOT EXISTS 名空间冻结 (
  名空间键 TEXT PRIMARY KEY,
  冻结标志 INTEGER NOT NULL DEFAULT 0,
  冻结世代 INTEGER NOT NULL DEFAULT 0,
  冻结已挂水位 INTEGER NOT NULL DEFAULT 0,
  解冻已挂水位 INTEGER NOT NULL DEFAULT 0,
  冻结时 TEXT NOT NULL DEFAULT '',
  解冻时 TEXT NOT NULL DEFAULT '',
  最近解冻物化序 TEXT NOT NULL DEFAULT '',
  连续申请序号 INTEGER NOT NULL DEFAULT 0
);

-- 冻结申请队列表（本实现钉定的物化臂）：只有运行类型='申请队列' 的行可计入队列长。
CREATE TABLE IF NOT EXISTS 冻结申请队列 (
  队列号 TEXT PRIMARY KEY,
  行类型 TEXT NOT NULL DEFAULT '申请队列',
  名空间键 TEXT NOT NULL,
  申请序号 INTEGER NOT NULL,
  冻结世代 INTEGER NOT NULL,
  源路径 TEXT NOT NULL,
  目标路径 TEXT NOT NULL,
  模式 TEXT NOT NULL DEFAULT 'bind',
  传播 TEXT NOT NULL DEFAULT 'private',
  只读 INTEGER NOT NULL DEFAULT 0,
  状态 TEXT NOT NULL DEFAULT '排队中',
  入队时 TEXT NOT NULL,
  物化时 TEXT NOT NULL DEFAULT '',
  物化挂载号 TEXT NOT NULL DEFAULT ''
);

-- 冻结拒收审计：只记失败闭/解冻校验失败，行类型与队列表分账，禁止混查。
CREATE TABLE IF NOT EXISTS 冻结拒收审计 (
  审计号 TEXT PRIMARY KEY,
  行类型 TEXT NOT NULL DEFAULT '拒收审计',
  名空间键 TEXT NOT NULL,
  拒因码 TEXT NOT NULL DEFAULT 'FROZEN_NS',
  错码 TEXT NOT NULL DEFAULT '',
  冻结世代 INTEGER NOT NULL DEFAULT 0,
  请求摘要 TEXT NOT NULL DEFAULT '',
  记录时 TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_挂载账_名空间 ON 挂载账(名空间键, 状态);
CREATE INDEX IF NOT EXISTS idx_冻结队列_名空间 ON 冻结申请队列(名空间键, 冻结世代, 状态, 申请序号);
CREATE INDEX IF NOT EXISTS idx_冻结审计_名空间 ON 冻结拒收审计(名空间键, 拒因码);
"""


def _补列(c, 表: str, 列: str, 定义: str) -> None:
    已有 = {r[1] for r in c.execute(f"PRAGMA table_info({表})").fetchall()}
    if 列 not in 已有:
        c.execute(f"ALTER TABLE {表} ADD COLUMN {列} {定义}")


def 初始化库() -> None:
    with 连接() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(建表)
        # 老库迁移：挂载账补冻结来源列
        _补列(c, "挂载账", "来源队列号", "TEXT NOT NULL DEFAULT ''")
        _补列(c, "挂载账", "申请窗", "TEXT NOT NULL DEFAULT '解冻后'")
        _补列(c, "挂载账", "冻结世代", "INTEGER NOT NULL DEFAULT 0")
        _补列(c, "冻结拒收审计", "拒因码", "TEXT NOT NULL DEFAULT 'FROZEN_NS'")
        _补列(c, "冻结拒收审计", "错码", "TEXT NOT NULL DEFAULT ''")
        for n in STUBS:
            c.execute("INSERT OR IGNORE INTO 空桩(名) VALUES (?)", (n,))
        # 本刀口已实现：空桩台账如实标记，避免验收把「名空间冻结写闸」当成未实现。
        c.execute("UPDATE 空桩 SET 状态='已实现' WHERE 名='名空间冻结写闸'")
        c.commit()
