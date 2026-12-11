import { useState } from "react";
import { api } from "./api.js";

const LABELS = {
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  supplier_name: "Supplier",
  customer_name: "Customer",
  subtotal: "Subtotal",
  tax: "Tax",
  total: "Total",
  currency: "Currency",
};
const STATUS = {
  match: "Match",
  different: "Values differ",
  missing: "Missing records",
  incomplete: "Missing values",
  unidentified: "Invoice number missing",
};

function ComparisonResults({ report }) {
  const [filter, setFilter] = useState("");
  const filenames = Object.fromEntries(report.documents.map(({ id, filename }) => [id, filename]));
  const records = report.records.map((record, index) => ({ record, index })).filter(({ record }) => {
    if (filter === "different") return record.fields.some((field) => field.differs);
    if (filter === "incomplete") return record.status === "incomplete" || record.fields.some((field) => field.incomplete);
    return !filter || record.status === filter;
  });

  return (
    <section aria-labelledby="comparison-results">
      <h3 id="comparison-results">Comparison results</h3>
      {report.notes.length > 0 && <ul>{report.notes.map((note, index) => <li key={index}>{note}</li>)}</ul>}
      <label>
        Show{" "}
        <select value={filter} onChange={(event) => setFilter(event.target.value)}>
          <option value="">All records</option>
          {Object.entries(STATUS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      <p role="status">{records.length} of {report.records.length} invoice records shown</p>
      {records.map(({ record, index }) => {
        const sources = Object.fromEntries(record.sources.map((source) => [source.document_id, source]));
        return (
          <article className="comparison-record" key={index}>
            <h4>{record.invoice_number || "Invoice without a number"} <span className={`badge compare-${record.status}`}>{STATUS[record.status]}</span></h4>
            {record.missing_document_ids.length > 0 && (
              <p>No matching record in {record.missing_document_ids.map((id) => filenames[id]).join(", ")}.</p>
            )}
            {record.fields.length > 0 && (
              <div className="comparison-table">
                <table aria-label={`Compared values for ${record.invoice_number || "invoice without a number"}`}>
                  <thead>
                    <tr>
                      <th scope="col">Field</th>
                      {report.documents.map(({ id, filename }) => (
                        <th key={id} scope="col">
                          {filename}
                          {sources[id]?.location && <small>{sources[id].location}</small>}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {record.fields.map(({ field, values, differs, incomplete }) => (
                      <tr key={field} className={differs ? "comparison-difference" : undefined}>
                        <th scope="row">
                          {LABELS[field] ?? field.replaceAll("_", " ")}
                          {differs && <small>Differs</small>}
                          {incomplete && <small>Missing value</small>}
                        </th>
                        {report.documents.map(({ id }) => (
                          <td key={id}>{sources[id] ? values[id] ?? "Not available" : "No record"}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>
        );
      })}
    </section>
  );
}

export function Comparison({ documents, onRemove }) {
  const [pending, setPending] = useState(false);
  const [response, setResponse] = useState(null);
  const current = response?.selection === documents ? response : null;

  async function compare() {
    setPending(true);
    setResponse(null);
    try {
      const report = await api.compare(documents.map(({ id }) => id));
      setResponse({ selection: documents, report });
    } catch (error) {
      const unavailable = error.status === 405 || (error.status === 404 && error.message === "Not Found");
      setResponse({
        selection: documents,
        error: unavailable ? "Document comparison is currently unavailable." : error.message,
      });
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="comparison" aria-labelledby="compare-heading">
      <h2 id="compare-heading">Compare documents</h2>
      <p>Select two or more processed files in the sidebar. You can search for more files while keeping your selections.</p>
      {documents.length > 0 && (
        <ul className="comparison-selection" aria-label="Selected documents">
          {documents.map(({ id, filename }) => (
            <li key={id}>
              <span>{filename}</span>
              <button type="button" aria-label={`Remove ${filename}`} onClick={() => onRemove(id)}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      <button className="comparison-action" type="button" onClick={compare} disabled={pending || documents.length < 2}>
        Compare {documents.length >= 2 ? `${documents.length} documents` : "documents"}
      </button>
      {pending && <p role="status">Matching invoice records…</p>}
      {current?.error && <p role="alert" className="error">{current.error}</p>}
      {current?.report && <ComparisonResults report={current.report} />}
    </section>
  );
}
