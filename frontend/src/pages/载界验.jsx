import React, { useEffect, useState } from "react";
import { get } from "../api.js";
import { Link } from "react-router-dom";

export default function 载界验() {
  const [v, setV] = useState(null);
  const [err, setErr] = useState("");
  const load = () => get("/载界验").then(setV).catch((e) => setErr(String(e)));
  useEffect(() => { load(); }, []);
  return (
    <div>
      <div className="牌">
        <h2>载界验</h2>
        <p>
          核对名空间、挂载与忙点账是否自洽；冻结名空间按「冻结灯亮 ⇒ 已挂增量 0」核证，
          违反即 <span className="bad">FREEZE_LEAK</span>。
        </p>
        <div className="行">
          <button onClick={load}>重新核对</button>
          <Link className="钮" to="/冻结页">去冻结页</Link>
        </div>
        {err && <p className="bad">{err}</p>}
        {v && (
          <>
            <p className={v.valid ? "ok" : "bad"}>{v.valid ? "通过" : "未过"} · {v.说明}</p>
            <div className="格网">
              <div className="格"><span className="静">名空间</span><b>{v.名空间数}</b></div>
              <div className="格"><span className="静">已挂</span><b>{v.已挂数}</b></div>
              <div className="格"><span className="静">忙点</span><b>{v.忙点数}</b></div>
              <div className="格"><span className="静">冻结错码</span><b className="path">{v.冻结错码}</b></div>
              <div className="格"><span className="静">物化臂</span><b className="path" style={{ fontSize: "0.85rem" }}>{v.冻结物化臂}</b></div>
            </div>
            {(v.冻结问题 || []).length > 0 && (
              <p className="bad">冻结问题：{v.冻结问题.join("；")}</p>
            )}
            {(v.issues || []).length > 0 && <p className="bad">问题：{v.issues.join("；")}</p>}
          </>
        )}
      </div>

      {v && (
        <div className="牌">
          <h2>冻结核证</h2>
          <p className="静">冻结灯、队列长、已挂增量三项与冻结页同源；冻结灯与队列长度必须同屏。</p>
          <table className="表">
            <thead>
              <tr><th>名空间</th><th>冻结灯</th><th>队列长</th><th>已挂增量</th><th>冻结水位</th><th>当前已挂</th><th>随访</th></tr>
            </thead>
            <tbody>
              {(v.冻结名空间 || []).map((r) => (
                <tr key={r.名空间键}>
                  <td className="path">{r.名空间键}<div className="静">{r.别名}</div></td>
                  <td>
                    <span className="灯" style={{ background: r.冻结灯光色 }} />
                    <b style={{ color: r.冻结灯光色 }}>{r.冻结灯}</b>
                  </td>
                  <td className="path"><b>{r.队列长度}</b></td>
                  <td className={r.已挂增量 === 0 ? "ok" : "bad"}><b>{r.已挂增量}</b></td>
                  <td className="path">{r.冻结已挂水位}</td>
                  <td className="path">{r.当前已挂数}</td>
                  <td><Link className="静" to="/冻结页">冻结页</Link></td>
                </tr>
              ))}
              {!(v.冻结名空间 || []).length && (
                <tr><td colSpan={7} className="静">尚无名空间</td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
