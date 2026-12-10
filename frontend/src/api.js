const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000/api/documents";

async function req(path, opts) {
  const r = await fetch(BASE + path, opts);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
}

export const api = {
  list: (status) => req(status ? `?status=${status}` : ""),
  get: (id) => req(`/${id}`),
  search: (q, mode) => req(`/search?q=${encodeURIComponent(q)}&mode=${mode}`),
  upload: (files) => {
    const fd = new FormData();
    [...files].forEach((f) => fd.append("files", f));
    return req("", { method: "POST", body: fd });
  },
  correct: (id, body) => req(`/${id}/result`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  reprocess: (id) => req(`/${id}/reprocess`, { method: "POST" }),
};
