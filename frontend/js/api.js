/**
 * Thin API client wrapper for the Shpres backend.
 * Never falls back to hardcoded data when the backend is unreachable.
 */
import { API_BASE_URL } from "../config.js";

export class ApiError extends Error {
  constructor(message, { status = 0, payload = null, isNetworkError = false } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
    this.isNetworkError = isNetworkError;
  }
}

function buildUrl(path, params = null) {
  const base = API_BASE_URL.replace(/\/+$/, "");
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const url = new URL(`${base}${cleanPath}`);

  if (params && typeof params === "object") {
    for (const [key, value] of Object.entries(params)) {
      if (value !== null && value !== undefined && value !== "") {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return url.toString();
}

async function request(method, path, { params = null, body = null } = {}) {
  const url = buildUrl(path, params);
  const options = {
    method,
    headers: { Accept: "application/json" },
  };

  if (body !== null) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(url, options);
  } catch (err) {
    throw new ApiError(
      `Unable to reach the Shpres backend at ${API_BASE_URL}. Please confirm the server is running.`,
      { isNetworkError: true }
    );
  }

  let payload = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const message =
      (payload && (payload.message || payload.reason || payload.error)) ||
      `Request failed with HTTP ${response.status}.`;
    throw new ApiError(message, { status: response.status, payload });
  }

  return payload;
}

export const api = {
  health: () => request("GET", "/api/health"),
  getWeather: (params) => request("GET", "/api/weather", { params }),
  getHotspots: (params) => request("GET", "/api/hotspots", { params }),
  getForecast: (params) => request("GET", "/api/forecast", { params }),
  getPriority: (params) => request("GET", "/api/priority", { params }),
  getShelters: () => request("GET", "/api/shelters"),
  updateShelterBeds: (shelterId, bedDelta) =>
    request("POST", "/api/shelters/update", {
      body: { shelter_id: shelterId, bed_delta: bedDelta },
    }),
  getTeams: () => request("GET", "/api/teams"),
  createDispatchPlan: (body = {}) =>
    request("POST", "/api/dispatch/plan", { body }),
  approveDispatchPlan: (planId = null) =>
    request("POST", "/api/dispatch/approve", {
      body: planId ? { plan_id: planId } : {},
    }),
  rerouteDispatchPlan: (shelterId) =>
    request("POST", "/api/dispatch/reroute", {
      body: { shelter_id: shelterId },
    }),
  submitReport: (body) => request("POST", "/api/reports", { body }),
  submitObservation: (body) => request("POST", "/api/observations", { body }),
  getAnalytics: () => request("GET", "/api/analytics"),
};
