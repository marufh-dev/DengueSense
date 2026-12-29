const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:5001";

// Render free tier can cold-start / drop a connection; a single
// "Failed to fetch" must not blank the summary or dashboard.
// GETs are idempotent, so retry them once with a bounded timeout.
// Writes are never retried (could double-submit).
const TIMEOUT_MS = 25000;
const WRITE_TIMEOUT_MS = 60000;

async function fetchOnce(path, options) {
  const { method = "GET", body, token, isFormData = false } = options;
  const headers = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  if (!isFormData && body !== undefined) headers["Content-Type"] = "application/json";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), method === "GET" ? TIMEOUT_MS : WRITE_TIMEOUT_MS);
  try {
    return await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      signal: controller.signal,
      body: isFormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
    });
  } finally {
    clearTimeout(timer);
  }
}

export async function apiRequest(path, options = {}) {
  const method = options.method || "GET";
  const attempts = method === "GET" ? 2 : 1;
  let lastErr;
  for (let i = 0; i < attempts; i++) {
    try {
      const res = await fetchOnce(path, options);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const err = new Error(data.error || `Request failed (${res.status})`);
        err.status = res.status;
        err.data = data;
        throw err;
      }
      return data;
    } catch (err) {
      if (method !== "GET" && err?.name === "AbortError") {
        err.uncertain = true;
        err.message = "Request timed out — it may already have been submitted. Check before submitting again.";
      }
      lastErr = err;
      if (err.status) throw err;
      if (i + 1 < attempts) await new Promise((r) => setTimeout(r, 1200));
    }
  }
  throw lastErr;
}
