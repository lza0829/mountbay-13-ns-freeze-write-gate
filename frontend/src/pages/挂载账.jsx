import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { get, post } from "../api.js";

export default function 挂载账() {
  const [rows, setRows] = useState([]);
  const [ns, setNs] = useState([]);
  const [讯, set讯] = useState("");
  const [err, setErr] = useState("");
  const load = async () => {
    setNs(await get("/名空间册"));
    setRows(await get("/挂载账"));
  };
  useEffect(() => { load().catch((e) => setErr(String(e))); }, []);
  async function 申请() {
    set讯(""); setErr("");
    try {
      let list = ns;
      if (!list.length) {
        const n = await post("/演示/入册", { 别名: "自动名空间" });
        list = [n];
        setNs(list);
      }
      const r = await post("/演示/申请挂载", {
        名空间键: list[0].名空间键,
        源路径: "/var/demo",
        目标路径: "/mnt/demo",
        传播: "private",
      });
      if (r.结果 === "已入队") {
        set讯(`该名空间冻结中：申请只入 fq- 队列 ${r.队列号}（序号 ${r.申请序号}），已挂增量 0，解冻后按序物化。`);
      } else {
        set讯(`放行态：已挂 ${r.挂载账?.挂载号}`);
      }
      await load();
    } catch (e) {
      setErr(String(e));
    }
  }
  return (
    <div className="牌">
      <h2>挂载账</h2>
      <p>源路径绑定到目标路径；状态为已挂 / 已卸。冻结窗内申请的条目解冻时按 fq- 队列序物化。</p>
      <div className="行">
        <button className="主钮" onClick={申请}>申请演示挂载</button>
        <Link className="钮" to="/冻结页">去冻结页看队列</Link>
      </div>
      {讯 && <p className="ok">{讯}</p>}
      {err && <p className="bad">{err}</p>}
      <table className="表">
        <thead>
          <tr><th>挂载号</th><th>名空间</th><th>源</th><th>目标</th><th>传播</th><th>状态</th><th>申请窗</th><th>来源队列号</th><th>冻结世代</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.挂载号}>
              <td className="path">{r.挂载号}</td>
              <td className="path">{r.名空间键}</td>
              <td className="path">{r.源路径}</td>
              <td className="path">{r.目标路径}</td>
              <td>{r.传播}</td>
              <td>{r.状态}</td>
              <td className={r.申请窗 === "冻结窗内申请" ? "path" : "静"}>{r.申请窗 || "解冻后"}</td>
              <td className="path">{r.来源队列号 || "—"}</td>
              <td className="静">{r.冻结世代 ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
