import { CONFIG } from "./config.js";

/**
 * Helper to invoke authenticated backend endpoints using the Cognito ID token.
 * Member 3 will connect Cognito authentication and bind UI handlers to these calls.
 */
export async function apiRequest(path, { method = "GET", body = null, idToken = null } = {}) {
  const headers = {
    "Content-Type": "application/json",
  };

  if (idToken) {
    headers.Authorization = `Bearer ${idToken}`;
  }

  const response = await fetch(`${CONFIG.apiBaseUrl}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : null,
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.message || `Request failed with status ${response.status}`);
  }
  return data;
}

function init() {
  const envBadge = document.getElementById("env-badge");
  if (envBadge) {
    const isConfigured = !CONFIG.apiBaseUrl.includes("<");
    envBadge.textContent = isConfigured
      ? `API: ${CONFIG.cognitoRegion}`
      : "Config: placeholders (update frontend/config.js)";
  }
}

document.addEventListener("DOMContentLoaded", init);
