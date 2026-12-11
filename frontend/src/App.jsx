import { useEffect, useState, useCallback } from "react";
import { api } from "./api.js";

const FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"];
const NUMERIC = ["subtotal", "tax", "total"];

function Detail({ id, onChanged }) {
  const [doc, setDoc] = useState(null);
  const [form, setForm] = useState({});
  const [err, setErr] = useState("");

  const load = useCallback(() => api.get(id).then((d) => { setDoc(d); setForm(d.result || {}); }), [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!doc || !["queued", "processing"].includes(doc.status)) return;
    const t = setTimeout(load, 2500);
    return () => clearTimeout(t);
  }, [doc, load]);

  if (!doc) return <p>Loading…</p>;
  const processing = ["queued", "processing"].includes(doc.status);
  const save = async () => {
    setErr("");
    const body = {};
    FIELDS.forEach((f) => {
      const v = form[f];
      body[f] = v === "" || v == null ? null : NUMERIC.includes(f) ? Number(v) : v;
    });
    try { setDoc(await api.correct(id, body)); onChanged(); } catch (e) { setErr(e.message); }
  };

  return (
    <div className="card">
      <h3>{doc.filename} <span className={`badge ${doc.status}`}>{doc.status}</span></h3>
      {doc.error && <p className="error">{doc.error}</p>}
      {doc.status === "failed" && <button onClick={() => api.reprocess(id).then(() => { load(); onChanged(); })}>Reprocess</button>}
      {doc.issues.length > 0 && (
        <ul className="issues">
          {doc.issues.map((i, k) => <li key={k} className={i.severity}><b>{i.code}</b> {i.message}</li>)}
        </ul>
      )}
      <div className="grid">
        {FIELDS.map((f) => (
          <label key={f}>{f}{doc.result?.uncertain_fields?.includes(f) && " ⚠"}
            <input value={form[f] ?? ""} onChange={(e) => setForm({ ...form, [f]: e.target.value })} />
          </label>
        ))}
      </div>
      {doc.result?.line_items?.length > 0 && (
        <table><thead><tr><th>Description</th><th>Qty</th><th>Unit</th><th>Amount</th></tr></thead>
          <tbody>{doc.result.line_items.map((l, k) => <tr key={k}><td>{l.description}</td><td>{l.quantity}</td><td>{l.unit_price}</td><td>{l.amount}</td></tr>)}</tbody></table>
      )}
      {err && <p className="error">{err}</p>}
      <button onClick={save} disabled={processing}>Save corrections</button>
      <details><summary>History</summary>{doc.events.map((e, k) => <div key={k}>{e.created_at} · {e.stage}: {e.message}</div>)}</details>
      <details><summary>Extracted text</summary><pre>{doc.extracted_text}</pre></details>
    </div>
  );
}

export default function App() {
  const [docs, setDocs] = useState([]);
  const [selected, setSelected] = useState(null);
  const [q, setQ] = useState("");
  const [searching, setSearching] = useState(false);
  const [err, setErr] = useState("");

  const refresh = useCallback(() => { if (!searching) api.list().then(setDocs).catch((e) => setErr(e.message)); }, [searching]);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    if (!docs.some((d) => ["queued", "processing"].includes(d.status))) return;
    const t = setInterval(refresh, 3000);
    return () => clearInterval(t);
  }, [docs, refresh]);

  const onUpload = async (e) => {
    setErr("");
    try { await api.upload(e.target.files); refresh(); } catch (x) { setErr(x.message); }
    e.target.value = "";
  };
  const onSearch = async (e) => {
    e.preventDefault();
    setErr("");
    if (!q.trim()) {
      setSearching(false);
      return;
    }
    try {
      setDocs(await api.search(q.trim()));
      setSearching(true);
    } catch (error) {
      setErr(error.message);
    }
  };

  return (
    <div className="layout">
      <aside>
        <h2>Document Intelligence</h2>
        <input type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv" onChange={onUpload} />
        <form onSubmit={onSearch}>
          <input placeholder="Search…" maxLength={2048} value={q} onChange={(e) => setQ(e.target.value)} />
          <button type="submit">Search</button>
        </form>
        {err && <p className="error">{err}</p>}
        <ul className="list">
          {docs.map((d) => (
            <li key={d.id} onClick={() => setSelected(d.id)} className={selected === d.id ? "active" : ""}>
              <span>{d.filename}</span><span className={`badge ${d.status}`}>{d.status}</span>
            </li>
          ))}
        </ul>
      </aside>
      <main>{selected ? <Detail key={selected} id={selected} onChanged={refresh} /> : <p>Upload or select a document.</p>}</main>
    </div>
  );
}
