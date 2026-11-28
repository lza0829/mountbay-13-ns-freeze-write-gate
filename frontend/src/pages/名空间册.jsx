import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { get, post } from "../api.js";

export default function 名空间册() {
  const [rows, setRows] = useState([]);
  const [总, set总] = useState(null);
  const [err, setErr] = useState("");
  const [讯, set讯] = useState("");
  const load = async () => {
    setRows(await get("/名空间册"));
    set总(await get("/ns/freeze"));
  };
  useEffect(() => { load().catch((e) => setErr(String(e))); }, []);

  const 总行 = (k) => (总?.行 || []).find((r) => r.名空间键 === k);

  async function 冻结(k) {
    try {
      await post(`/ns/freeze/${k}`);
      set讯(`已冻结 ${k}：冻结灯亮，新申请只入 fq- 队列`);
      await load();
    } catch (e) { setErr(String(e)); }
  }
  async function 解冻(k) {
    try {
      const r = await post(`/ns/thaw/${k}`);
      set讯(`已解冻 ${k}：物化 ${r.物化数} 条，序 [${(r.物化序 || []).join(" → ") || "空"}]`);
      await load();
    } catch (e) { setErr(String(e)); }
  }

  return (
    <div className="牌">
      <h2>名空间册</h2>
      <p>登记可挂载的名空间边界（主机或模拟容器）；冻结灯与队列长与冻结页、载界验同源。</p>
      <div className="行">
        <button className="主钮" onClick={() => post("/演示/入册", { 别名: "演示名空间" }).then(load).catch((e) => setErr(String(e)))}>
          登记演示名空间
        </button>
        <Link className="钮" to="/冻结页">去冻结页</Link>
      </div>
      {讯 && <p className="ok">{讯}</p>}
      {err && <p className="bad">{err}</p>}
      <table className="表">
        <thead>
          <tr><th>键</th><th>别名</th><th>类型</th><th>冻结灯</th><th>队列长</th><th>已挂增量</th><th>入册时</th><th>操作</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const 冻 = 总行(r.名空间键) || r;
            const 灯色 = 冻.冻结灯光色 || (冻.冻结标志 ? "var(--bad)" : "var(--ok)");
            return (
              <tr key={r.名空间键}>
                <td className="path">{r.名空间键}</td>
                <td>{r.别名}</td>
                <td>{r.类型}</td>
                <td>
                  <span className="灯" style={{ background: 灯色 }} />
                  <b style={{ color: 灯色 }}>{冻.冻结灯 || (冻.冻结标志 ? "冻结" : "放行")}</b>
                </td>
                <td className="path"><b>{冻.队列长度 ?? 0}</b></td>
                <td className={(冻.已挂增量 ?? 0) === 0 ? "ok" : "bad"}>{冻.已挂增量 ?? 0}</td>
                <td className="静">{r.入册时}</td>
                <td className="行">
                  {冻.冻结标志 ? (
                    <button onClick={() => 解冻(r.名空间键)}>解冻</button>
                  ) : (
                    <button onClick={() => 冻结(r.名空间键)}>冻结</button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
