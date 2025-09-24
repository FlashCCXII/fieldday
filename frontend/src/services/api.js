// src/services/api.js

const API_BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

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
      const errorData = await res.json();
      throw new Error(errorData.message || "GET request failed");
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
      const errorData = await res.json();
      throw new Error(errorData.message || "POST request failed");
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
      const errorData = await res.json();
      throw new Error(errorData.message || "PUT request failed");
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
      const errorData = await res.json();
      throw new Error(errorData.message || "DELETE request failed");
    }
    return res.json();
  },
};
