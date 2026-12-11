const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000/api/documents";

async function req(path, opts) {
  const r = await fetch(BASE + path, opts);
  if (!r.ok) {
    const { detail } = await r.json().catch(() => ({}));
    const message = Array.isArray(detail)
      ? detail.map(({ loc, msg }) => `${loc.slice(1).join(".")}: ${msg}`).join("; ")
      : detail;
    throw Object.assign(new Error(message || r.statusText || `Request failed (${r.status})`), { status: r.status });
  }
  return r.json();
}

export const api = {
  list: (signal) => req("", { signal }),
  get: (id, signal) => req(`/${id}`, { signal }),
  search: (q, signal) => req(`/search?q=${encodeURIComponent(q)}`, { signal }),
  compare: (ids) => req("/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ document_ids: ids }),
  }),
  upload: (files) => {
    const fd = new FormData();
    [...files].forEach((f) => fd.append("files", f));
    return req("", { method: "POST", body: fd });
  },
  correct: (id, body) => req(`/${id}/result`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  reprocess: (id) => req(`/${id}/reprocess`, { method: "POST" }),
};
