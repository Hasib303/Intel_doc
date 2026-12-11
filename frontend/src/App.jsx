import { useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import { Comparison } from "./Comparison.jsx";

const FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"];
const LINE_FIELDS = {
  description: "Description", quantity: "Qty", unit_price: "Unit price", amount: "Amount",
};
const isProcessing = ({ status }) => status === "queued" || status === "processing";

function Detail({ id, onChanged }) {
  const [doc, setDoc] = useState(null);
  const [form, setForm] = useState({});
  const [err, setErr] = useState("");
  const [pending, setPending] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function load(polling = false) {
      try {
        const next = await api.get(id, controller.signal);
        if (controller.signal.aborted) return;
        setDoc(next);
        setForm(next.result || {});
        setErr("");
        polling = isProcessing(next);
      } catch (error) {
        if (controller.signal.aborted) return;
        setErr(error.message);
      }
      if (polling) timer = setTimeout(() => load(true), 2500);
    }
    load(revision > 0);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, revision]);

  if (!doc) return err ? <p className="error" role="alert">{err}</p> : <p>Loading…</p>;
  const editingDisabled = isProcessing(doc) || pending;
  const changes = {};
  for (const field of FIELDS) {
    const value = form[field] === "" ? null : form[field] ?? null;
    if (value !== (doc.result?.[field] ?? null)) changes[field] = value;
  }
  if (form.line_items !== doc.result?.line_items) changes.line_items = form.line_items;

  const save = async () => {
    setErr("");
    setPending(true);
    try {
      const next = await api.correct(id, changes);
      setDoc(next);
      setForm(next.result || {});
      onChanged();
    } catch (error) {
      setErr(error.message);
    } finally {
      setPending(false);
    }
  };

  const reprocess = async () => {
    setErr("");
    setPending(true);
    try {
      const next = await api.reprocess(id);
      setDoc({ ...doc, ...next });
      setRevision((current) => current + 1);
      onChanged();
    } catch (error) {
      setErr(error.message);
    } finally {
      setPending(false);
    }
  };

  const editLine = (index, field, value) => {
    const lineItems = form.line_items.map((line, row) => row === index
      ? { ...line, [field]: value === "" ? null : value }
      : line);
    setForm({ ...form, line_items: lineItems });
  };

  return (
    <div className="card">
      <h3>{doc.filename} <span className={`badge ${doc.status}`}>{doc.status}</span></h3>
      {doc.error && <p className="error">{doc.error}</p>}
      {doc.status === "failed" && <button onClick={reprocess} disabled={pending}>Reprocess</button>}
      {doc.issues.length > 0 && (
        <ul className="issues">
          {doc.issues.map((i, k) => <li key={k} className={i.severity}><b>{i.code}</b> {i.message}</li>)}
        </ul>
      )}
      <div className="grid">
        {FIELDS.map((f) => (
          <label key={f}>{f}{doc.result?.uncertain_fields?.includes(f) && " ⚠"}
            <input value={form[f] ?? ""} disabled={editingDisabled} onChange={(e) => setForm({ ...form, [f]: e.target.value })} />
          </label>
        ))}
      </div>
      {form.line_items?.length > 0 && (
        <table>
          <thead><tr>{Object.values(LINE_FIELDS).map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
          <tbody>
            {form.line_items.map((line, index) => (
              <tr key={index}>
                {Object.entries(LINE_FIELDS).map(([field, label]) => (
                  <td key={field}>
                    <input
                      aria-label={`${label}, line item ${index + 1}`}
                      value={line[field] ?? ""}
                      disabled={editingDisabled}
                      size={field === "description" ? 20 : 8}
                      inputMode={field === "description" ? undefined : "decimal"}
                      onChange={(event) => editLine(index, field, event.target.value)}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {err && <p className="error" role="alert">{err}</p>}
      <button onClick={save} disabled={editingDisabled || !Object.keys(changes).length}>Save corrections</button>
      <details><summary>History</summary>{doc.events.map((e, k) => <div key={k}>{e.created_at} · {e.stage}: {e.message}</div>)}</details>
      <details><summary>Extracted text</summary><pre>{doc.extracted_text}</pre></details>
    </div>
  );
}

export default function App() {
  const [selected, setSelected] = useState(null);
  const [q, setQ] = useState("");
  const [view, setView] = useState({ query: "" });
  const [results, setResults] = useState(null);
  const [uploadError, setUploadError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [compareMode, setCompareMode] = useState(false);
  const [comparisonDocs, setComparisonDocs] = useState([]);
  const searchInput = useRef(null);
  const currentResults = results?.view === view ? results : null;
  const docs = currentResults?.rows ?? [];

  const refresh = () => setView((current) => ({ ...current }));
  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function load(polling = false) {
      try {
        const rows = view.query
          ? await api.search(view.query, controller.signal)
          : await api.list(controller.signal);
        if (controller.signal.aborted) return;
        setResults({ view, rows, error: "" });
        polling = rows.some(isProcessing);
      } catch (error) {
        if (controller.signal.aborted) return;
        setResults((previous) => ({
          view,
          rows: previous?.view === view ? previous.rows : [],
          error: error.message,
        }));
      }
      if (polling) timer = setTimeout(() => load(true), 3000);
    }
    load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [view]);

  const onUpload = async (event) => {
    const input = event.currentTarget;
    if (!input.files.length) return;
    setUploadError("");
    setUploading(true);
    try {
      const uploaded = await api.upload(input.files);
      const recent = { query: "" };
      setResults({ view: recent, rows: uploaded, error: "" });
      setSelected(uploaded[0]?.id ?? null);
      setQ("");
      setView(recent);
    } catch (error) {
      setUploadError(error.message);
    } finally {
      input.value = "";
      setUploading(false);
    }
  };
  const onSearch = (event) => {
    event.preventDefault();
    const query = q.trim();
    setQ(query);
    setView({ query });
  };

  const clearSearch = () => {
    setQ("");
    if (view.query) setView({ query: "" });
    searchInput.current?.focus();
  };

  const removeFromComparison = (id) => {
    setComparisonDocs((current) => current.filter((doc) => doc.id !== id));
  };

  return (
    <div className="layout">
      <aside>
        <h2>Document Intelligence</h2>
        <input type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv" onChange={onUpload} disabled={uploading} />
        {uploading && <p role="status">Uploading…</p>}
        <form className="search-form" role="search" onSubmit={onSearch}>
          <input
            ref={searchInput}
            type="search"
            maxLength={2048}
            aria-label="Search documents"
            placeholder="Search documents…"
            value={q}
            onChange={(event) => setQ(event.target.value)}
          />
          <button type="submit">Search</button>
          {(q || view.query) && <button type="button" onClick={clearSearch}>Clear</button>}
        </form>
        {uploadError && <p className="error" role="alert">{uploadError}</p>}
        {currentResults?.error && <p className="error" role="alert">{currentResults.error}</p>}
        {view.query && !currentResults?.error && (
          <p className="search-status" role="status">
            {!currentResults
              ? `Searching for “${view.query}”…`
              : docs.length
                ? `Showing ${docs.length} ${docs.length === 1 ? "result" : "results"} for “${view.query}”.`
                : `No documents found for “${view.query}”.`}
          </p>
        )}
        <button type="button" aria-pressed={compareMode} onClick={() => setCompareMode(!compareMode)}>
          {compareMode ? "Back to document review" : "Compare documents"}
        </button>
        <ul className="list" aria-label={view.query ? "Search results" : "Recent documents"} aria-busy={!currentResults}>
          {docs.map((d) => {
            if (compareMode) {
              const checked = comparisonDocs.some((doc) => doc.id === d.id);
              const ready = d.status === "completed" || d.status === "needs_review";
              return (
                <li key={d.id} className={`comparison-option${checked ? " active" : ""}`}>
                  <label>
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={!checked && !ready}
                      onChange={() => checked
                        ? removeFromComparison(d.id)
                        : setComparisonDocs((current) => [...current, { id: d.id, filename: d.filename }])}
                    />
                    <span>{d.filename}</span>
                  </label>
                  <span className={`badge ${d.status}`}>{d.status}</span>
                </li>
              );
            }
            return (
              <li key={d.id} className={`document-option${selected === d.id ? " active" : ""}`}>
                <button type="button" className="document-link" aria-current={selected === d.id ? "true" : undefined} onClick={() => setSelected(d.id)}>
                  <span>{d.filename}</span><span className={`badge ${d.status}`}>{d.status}</span>
                </button>
              </li>
            );
          })}
        </ul>
      </aside>
      <main>
        {compareMode
          ? <Comparison documents={comparisonDocs} onRemove={removeFromComparison} />
          : selected
            ? <Detail key={selected} id={selected} onChanged={refresh} />
            : <p>Upload or select a document.</p>}
      </main>
    </div>
  );
}
