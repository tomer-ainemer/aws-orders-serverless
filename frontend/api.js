// One function per backend endpoint. See docs/api-contract.md.
import { CONFIG } from "./config.js";
import { getIdToken } from "./auth.js";

export class SessionExpiredError extends Error {}

async function request(method, path, body) {
  const idToken = await getIdToken().catch((error) => {
    if (error.code === "NotAuthorizedException") return null; // refresh token expired or revoked
    throw error;
  });
  if (!idToken) throw new SessionExpiredError();

  const response = await fetch(CONFIG.apiBaseUrl + path, {
    method,
    headers: { Authorization: `Bearer ${idToken}`, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) throw new SessionExpiredError();
  if (!response.ok) {
    const error = new Error(data.message || `The request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return data;
}

const orderPath = (orderId) => `/orders/${encodeURIComponent(orderId)}`;

export const createOrder = (fields) => request("POST", "/orders", fields);
export const listOrders = (sort) => request("GET", `/orders?sort=${sort}`);
export const getOrder = (orderId) => request("GET", orderPath(orderId));
export const updateOrder = (orderId, fields) => request("PUT", orderPath(orderId), fields);
export const deleteOrder = (orderId) => request("DELETE", orderPath(orderId));
export const subscribe = () => request("POST", "/notifications/subscribe", {});
export const unsubscribe = () => request("POST", "/notifications/unsubscribe", {});
export const createDeletedOrdersReport = () => request("POST", "/reports/deleted-orders", {});
export const analyzePhoto = (imageBase64) =>
  request("POST", "/extension", { action: "analyze_image", image_base64: imageBase64 });
