// src/services/api.js

// An EMPTY string is meaningful: it means "same origin", which is how the
// single-service deployment works (FastAPI serves the built frontend, so
// /teams resolves against the page's own host). `||` would treat "" as
// missing and wrongly fall back to localhost in production, so use `??`,
// which only substitutes when the variable is genuinely undefined.
export const API_BASE = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

// FastAPI returns errors as { "detail": "..." } (or a list of validation
// errors for 422s). Older code here looked for `.message`, which FastAPI
// never sends, so real backend error text was always swallowed.
async function extractErrorMessage(res, fallback) {
  let errorData = null;
  try {
    errorData = await res.json();
  } catch {
    // Response wasn't JSON (e.g. HTML error page) - fall through to fallback.
  }

  if (errorData) {
    if (typeof errorData.detail === "string") return errorData.detail;
    if (Array.isArray(errorData.detail)) {
      // FastAPI/Pydantic validation error format
      return errorData.detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
    }
    if (typeof errorData.message === "string") return errorData.message;
  }

  return `${fallback} (${res.status} ${res.statusText})`;
}

export const api = {
  get: async (endpoint, token = null) => {
    const res = await fetch(`${API_BASE}${endpoint}`, {
      method: "GET",
      headers: {
        "Content-Type": "application/json",
        ...(token && { Authorization: `Bearer ${token}` }),
      },
    });
    if (!res.ok) {
      throw new Error(await extractErrorMessage(res, "GET request failed"));
    }
    return res.json();
  },

  post: async (endpoint, data, token = null) => {
    const res = await fetch(`${API_BASE}${endpoint}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token && { Authorization: `Bearer ${token}` }),
      },
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      throw new Error(await extractErrorMessage(res, "POST request failed"));
    }
    return res.json();
  },

  put: async (endpoint, data, token = null) => {
    const res = await fetch(`${API_BASE}${endpoint}`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        ...(token && { Authorization: `Bearer ${token}` }),
      },
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      throw new Error(await extractErrorMessage(res, "PUT request failed"));
    }
    return res.json();
  },

  // Additive: partial updates (a bet's status) shouldn't have to send the whole
  // resource back, which is what the existing `put` would imply.
  patch: async (endpoint, data, token = null) => {
    const res = await fetch(`${API_BASE}${endpoint}`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        ...(token && { Authorization: `Bearer ${token}` }),
      },
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      throw new Error(await extractErrorMessage(res, "PATCH request failed"));
    }
    return res.json();
  },

  delete: async (endpoint, token = null) => {
    const res = await fetch(`${API_BASE}${endpoint}`, {
      method: "DELETE",
      headers: {
        "Content-Type": "application/json",
        ...(token && { Authorization: `Bearer ${token}` }),
      },
    });
    if (!res.ok) {
      throw new Error(await extractErrorMessage(res, "DELETE request failed"));
    }
    return res.json();
  },
};
