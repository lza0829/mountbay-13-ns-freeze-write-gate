import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

/* 冻结页：冻结灯 / 队列长 / 已挂增量同屏；闸门永远不靠按钮 disabled 冒充。
   请求径必须真的打到后端写闸——按钮始终可点，结果由冻结页与拒收审计说清楚。 */
export default function 冻结页() {
  const [总, set总] = useState(null);
  const [选, set选] = useState("");
  const [页, set页] = useState(null);
  const [讯, set讯] = useState("");
  const [错, set错] = useState("");
  const [枪, set枪] = useState(null);

  const 载总表 = () => get("/ns/freeze").then(set总).catch((e) => set错(String(e)));
  const 载详情 = (k) => (k ? get(`/ns/freeze/${k}`).then(set页).catch((e) => set错(String(e))) : null);
  useEffect(() => { 载总表(); }, []);
  useEffect(() => { 载详情(选); }, [选]);

  const 刷 = async (k) => {
    await 载总表();
    if (k) await 载详情(k);
  };

  async function 冻结(k) {
    set错(""); set讯("");
    try {
      const r = await post(`/ns/freeze/${k}`);
      set讯(`已冻结 ${k}（世代 ${r.冻结世代}，水位 ${r.冻结已挂水位 ?? "—"}）`);
      set选(k);
      await 刷(k);
    } catch (e) { set错(String(e)); }
  }

  async function 解冻(k) {
    set错(""); set讯("");
    try {
      const r = await post(`/ns/thaw/${k}`);
      set讯(`已解冻 ${k}：按申请序 [${(r.物化序 || []).join(" → ") || "空"}] 物化 ${r.物化数} 条，水位 ${r.冻结已挂水位} → ${r.解冻已挂水位}`);
      await 刷(k);
    } catch (e) { set错(String(e)); }
  }

  async function 申请(k) {
    set错(""); set讯("");
    try {
      const r = await post("/演示/申请挂载", {
        名空间键: k,
        源路径: `/frozen/src/${Date.now()}`,
        目标路径: `/frozen/dst/${Date.now()}`,
        传播: "private",
      });
      if (r.结果 === "已入队") set讯(`冻结中：已入 fq- 队列 ${r.队列号}（申请序号 ${r.申请序号}，冻结世代 ${r.冻结世代}），已挂增量 0`);
      else set讯(`放行态：直接已挂 ${r.挂载账?.挂载号}（来源队列号为空）`);
      await 刷(k);
    } catch (e) { set错(String(e)); }
  }

  async function 抢锁(k) {
    set错(""); set枪(null);
    try {
      set枪(await post(`/ns/freeze/${k}/race?轮数=12`));
      await 刷(k);
    } catch (e) { set错(String(e)); }
  }

  const 当前 = 页 || 总?.行?.find((r) => r.名空间键 === 选);

  return (
    <div>
      <div className="牌">
        <h2>冻结写闸</h2>
        <p>
          物化臂：<b className="path">{总?.冻结物化臂 || "…"}</b> · 错码{" "}
          <b className="path">{总?.冻结错码 || "FREEZE_LEAK"}</b> · 拒因枚举{" "}
          <b className="path">{(总?.拒因枚举 || []).join(" / ")}</b>
        </p>
        <p className="静">
          冻结中申请只落 <span className="path">fq-</span> 队列行，不建已挂；解冻按申请序号单调物化。
          冻结灯、队列长、已挂增量恒在同一屏，只看账不看按钮。
        </p>
        {讯 && <p className="ok">{讯}</p>}
        {错 && <p className="bad">{错}</p>}
      </div>

      <div className="牌">
        <h2>冻结页表格</h2>
        <p className="静">冻结灯 / 队列长 / 已挂增量同屏；点选一行查看队列与拒收审计。</p>
        <table className="表">
          <thead>
            <tr>
              <th>名空间</th><th>冻结灯</th><th>队列长</th><th>已挂增量</th>
              <th>冻结水位</th><th>当前已挂</th><th>valid</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            {(总?.行 || []).map((r) => (
              <tr
                key={r.名空间键}
                onClick={() => set选(r.名空间键)}
                style={{ cursor: "pointer", background: 选 === r.名空间键 ? "rgba(61,184,160,0.08)" : undefined }}
              >
                <td className="path">{r.名空间键}<div className="静">{r.别名}</div></td>
                <td>
                  <span className="灯" style={{ background: r.冻结灯光色 }} />
                  <b style={{ color: r.冻结灯光色 }}>{r.冻结灯}</b>
                </td>
                <td><b className="path">{r.队列长度}</b></td>
                <td className={r.已挂增量 === 0 ? "ok" : "bad"}><b>{r.已挂增量}</b></td>
                <td className="path">{r.冻结已挂水位}</td>
                <td className="path">{r.当前已挂数}</td>
                <td className={r.valid ? "ok" : "bad"}>{r.valid ? "valid" : "FREEZE_LEAK"}</td>
                <td className="行" onClick={(e) => e.stopPropagation()}>
                  {r.冻结标志 ? (
                    <button onClick={() => 解冻(r.名空间键)}>解冻</button>
                  ) : (
                    <button onClick={() => 冻结(r.名空间键)}>冻结</button>
                  )}
                  <button onClick={() => 申请(r.名空间键)}>申请挂载</button>
                  <button onClick={() => 抢锁(r.名空间键)}>抢锁自检</button>
                </td>
              </tr>
            ))}
            {!(总?.行 || []).length && (
              <tr><td colSpan={8} className="静">尚无名空间，先去名空间册登记。</td></tr>
            )}
          </tbody>
        </table>
      </div>

      {当前 && (
        <div className="牌">
          <h2>冻结详情 · <span className="path">{当前.名空间键}</span></h2>
          <div className="格网">
            <div className="格"><span className="静">冻结灯</span><b style={{ color: 当前.冻结灯光色 }}>{当前.冻结灯}</b></div>
            <div className="格"><span className="静">队列长</span><b>{当前.队列长度}</b></div>
            <div className="格"><span className="静">已挂增量</span><b className={当前.已挂增量 === 0 ? "ok" : "bad"}>{当前.已挂增量}</b></div>
            <div className="格"><span className="静">冻结世代</span><b>{当前.冻结世代}</b></div>
            <div className="格"><span className="静">最近解冻物化序</span><b className="path">{当前.最近解冻物化序 || "—"}</b></div>
            <div className="格"><span className="静">拒收审计</span><b>{当前.拒收审计数 ?? "—"}</b></div>
          </div>

          <h3>fq- 队列</h3>
          <table className="表">
            <thead>
              <tr><th>队列号</th><th>行类型</th><th>申请序号</th><th>冻结世代</th><th>源</th><th>目标</th><th>状态</th><th>物化挂载</th></tr>
            </thead>
            <tbody>
              {(当前.队列 || []).map((q) => (
                <tr key={q.队列号}>
                  <td className="path">{q.队列号}</td>
                  <td>{q.行类型}</td>
                  <td className="path">{q.申请序号}</td>
                  <td className="path">{q.冻结世代}</td>
                  <td className="path">{q.源路径}</td>
                  <td className="path">{q.目标路径}</td>
                  <td className={q.状态 === "排队中" ? "path" : "静"}>{q.状态}</td>
                  <td className="path">{q.物化挂载号 || "—"}</td>
                </tr>
              ))}
              {!(当前.队列 || []).length && <tr><td colSpan={8} className="静">队列为空</td></tr>}
            </tbody>
          </table>

          <h3>拒收审计（行类型独立，禁止与队列混查）</h3>
          <table className="表">
            <thead>
              <tr><th>审计号</th><th>行类型</th><th>拒因码</th><th>错码</th><th>冻结世代</th><th>请求摘要</th><th>记录时</th></tr>
            </thead>
            <tbody>
              {(当前.拒收审计 || []).map((a) => (
                <tr key={a.审计号}>
                  <td className="path">{a.审计号}</td>
                  <td>{a.行类型}</td>
                  <td className="path">{a.拒因码}</td>
                  <td className={a.错码 ? "bad" : "静"}>{a.错码 || "—"}</td>
                  <td className="path">{a.冻结世代}</td>
                  <td className="静">{a.请求摘要}</td>
                  <td className="静">{a.记录时}</td>
                </tr>
              ))}
              {!(当前.拒收审计 || []).length && <tr><td colSpan={7} className="静">暂无拒收审计</td></tr>}
            </tbody>
          </table>
          {(当前.issues || []).length > 0 && (
            <p className="bad">问题：{当前.issues.join("；")}</p>
          )}
        </div>
      )}

      {枪 && (
        <div className="牌">
          <h2>解冻与申请抢锁</h2>
          <p className={枪.全过 ? "ok" : "bad"}>
            {枪.全过 ? "全过" : "未过"} · {枪.轮数} 轮 · {枪.物化臂}
          </p>
          <table className="表">
            <thead><tr><th>轮</th><th>申请结果</th><th>解冻物化数</th><th>物化序</th><th>最终已挂增量</th><th>判据</th></tr></thead>
            <tbody>
              {枪.明细.map((d) => (
                <tr key={d.轮}>
                  <td className="path">{d.轮}</td>
                  <td className={d.申请结果 ? "path" : "bad"}>{d.申请结果 || "—"}</td>
                  <td className="path">{d.解冻物化数 ?? "—"}</td>
                  <td className="path">{(d.解冻物化序 || []).join("→") || "—"}</td>
                  <td className={d.最终已挂增量 === 1 ? "ok" : "bad"}>{d.最终已挂增量}</td>
                  <td className={d.通过 ? "ok" : "bad"}>
                    {d.通过 ? "通过" : d.判据.filter((x) => !x.过).map((x) => x.项).join("；")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
