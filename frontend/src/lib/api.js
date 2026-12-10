// Every request carries the session cookie. State-changing requests add
// the X-Sonus header the backend requires (CSRF protection).

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function call(path, { method = "GET", body, form } = {}) {
  const headers = {};
  if (method !== "GET") headers["X-Sonus"] = "1";
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
    });
  } catch {
    throw new ApiError("Can't reach Sonus. Is `python run.py` still running?", 0);
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (typeof data.detail === "string") detail = data.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(detail, response.status);
  }
  return response.status === 204 ? null : response.json();
}

const qs = (params) => {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") search.set(k, v);
  });
  const s = search.toString();
  return s ? `?${s}` : "";
};

export const api = {
  setup: () => call("/api/setup"),
  me: () => call("/api/me"),
  updateMe: (body) => call("/api/me", { method: "PATCH", body }),
  deleteMe: () => call("/api/me", { method: "DELETE" }),
  logout: () => call("/api/auth/logout", { method: "POST" }),
  logoutEverywhere: () => call("/api/auth/logout-everywhere", { method: "POST" }),

  summary: (r) => call(`/api/stats/summary${qs(r)}`),
  timeline: (r) => call(`/api/stats/timeline${qs(r)}`),
  top: (kind, r, extra = {}) => call(`/api/stats/top/${kind}${qs({ ...r, ...extra })}`),
  patterns: (r) => call(`/api/stats/patterns${qs(r)}`),
  history: (r, extra = {}) => call(`/api/stats/history${qs({ ...r, ...extra })}`),
  spotifyTop: (kind, timeRange) => call(`/api/spotify/top/${kind}${qs({ time_range: timeRange })}`),

  syncStatus: () => call("/api/sync/status"),
  syncNow: () => call("/api/sync/now", { method: "POST" }),
  upload: (file) => {
    const form = new FormData();
    form.append("file", file);
    return call("/api/imports", { method: "POST", form });
  },
  importStatus: (id) => call(`/api/imports/${id}`),
};
