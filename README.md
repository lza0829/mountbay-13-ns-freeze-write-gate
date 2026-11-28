# 载界（mountbay）

系统与底层 · 操作系统/内核 · 挂载子系统模拟  
前端 http://127.0.0.1:7200 · 接口 http://127.0.0.1:12200

```bash
docker compose up -d --build
```

## 名空间冻结写闸

冻结灯亮着时，挂载账不得冒出新「已挂」。本实现钉死的物化臂是
**冻结申请队列表世代臂**：

| 场景 | 行为 |
| --- | --- |
| 冻结中申请 | 只写 `冻结申请队列` 里 `fq-` 前缀、`行类型='申请队列'` 的可查队列行；**不建已挂** |
| 冻结中卸载 / 改传播 / 占忙点 | 失败闭（409），落 `冻结拒收审计` 行（`行类型='拒收审计'`，拒因 `FROZEN_NS`） |
| 解冻 | 同票清标志 → 按 `申请序号` 单调物化该冻结世代的队列行 → 关闸；失败整笔回滚 |
| 冻结窗内冒出已挂 | 冻结页 `valid=false`、载界验判红，错码 **FREEZE_LEAK**；解冻 409 并留审计 |

硬约束落点：

* **冻结开关与申请写闸同票**：所有判定+写入在同一个 `BEGIN IMMEDIATE` 事务里。
* **半截申请整笔回滚**：申请口的校验先于写队列/写账，异常一律 `rollback()`。
* **拒绝前端按钮冒充闸**：冻结页按钮不做 `disabled` 门禁，结果只由后端与账说话。
* **邻名空间冻结灯不串用**：冻结态、队列、水位均按 `名空间键` 隔离。
* **拒收审计与队列行分类型字段**：`行类型` 分别为 `拒收审计` / `申请队列`，核证禁止混查。

### 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/ns/freeze/{ns_key}` | 冻结（建世代、锚已挂水位） |
| POST | `/ns/thaw/{ns_key}` | 解冻（按申请序号单调物化队列） |
| GET | `/ns/freeze/{ns_key}` | 冻结页：冻结态 / `队列长度` / `已挂增量` / `valid` |
| GET | `/ns/freeze` | 冻结页表格：灯 / 队列长 / 已挂增量同屏 |
| GET | `/ns/freeze_check` | 自动化核证口（与 `/载界验` 同源） |
| POST | `/演示/申请挂载` | 统一申请口：冻结中返回 `已入队` + `fq-` 队列号 |

### 验收

```bash
# 对已起实例跑（含偷建已挂负例，需同库路径）
python3 fixtures/13-ns-freeze-write-gate/assert_freeze_delta0.py --base http://127.0.0.1:12200 \
  --偷建 --库路径 /path/to/载界.db
python3 fixtures/13-ns-freeze-write-gate/race_thaw_apply.py --base http://127.0.0.1:12200 --轮数 24

# 或一键自起独立 uvicorn 跑全套
python3 fixtures/13-ns-freeze-write-gate/本地验收.py
```

夹具：`fixtures/13-ns-freeze-write-gate/freeze_queue/`（本臂）与
`fixtures/13-ns-freeze-write-gate/deny_audit/`（对照臂，证明两臂可区分）。
