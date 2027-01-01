// Sign-up, sign-in and sign-out against Amazon Cognito.
// Cognito's public API is plain HTTPS + JSON, so no SDK or library is needed.
import { CONFIG } from "./config.js";

const COGNITO_URL = `https://cognito-idp.${CONFIG.cognitoRegion}.amazonaws.com/`;
const STORAGE_KEY = `orders-session-${CONFIG.cognitoClientId}`;

async function cognito(action, params) {
  const response = await fetch(COGNITO_URL, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-amz-json-1.1",
      "X-Amz-Target": `AWSCognitoIdentityProviderService.${action}`,
    },
    body: JSON.stringify({ ClientId: CONFIG.cognitoClientId, ...params }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.message || `Cognito ${action} failed`);
    error.code = (data.__type || "").split("#").pop();
    throw error;
  }
  return data;
}

// sessionStorage: the session survives a page refresh and ends when the tab closes.
const loadSession = () => JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "null");
const saveSession = (session) => sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));

// Read the JWT payload for display and expiry only. Verification happens in API Gateway.
function readClaims(idToken) {
  const base64 = idToken.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(bytes));
}

export const signUp = (email, password) =>
  cognito("SignUp", {
    Username: email,
    Password: password,
    UserAttributes: [{ Name: "email", Value: email }],
  });

export const confirmSignUp = (email, code) =>
  cognito("ConfirmSignUp", { Username: email, ConfirmationCode: code });

export const resendCode = (email) => cognito("ResendConfirmationCode", { Username: email });

export async function signIn(email, password) {
  const { AuthenticationResult } = await cognito("InitiateAuth", {
    AuthFlow: "USER_PASSWORD_AUTH",
    AuthParameters: { USERNAME: email, PASSWORD: password },
  });
  if (!AuthenticationResult) throw new Error("This account needs an extra sign-in step that isn't supported here.");
  saveSession({
    idToken: AuthenticationResult.IdToken,
    refreshToken: AuthenticationResult.RefreshToken,
  });
}

export async function signOut() {
  const session = loadSession();
  sessionStorage.removeItem(STORAGE_KEY);
  // Also revoke the refresh token, so it can't be used to get new ID tokens.
  if (session) await cognito("RevokeToken", { Token: session.refreshToken }).catch(() => {});
}

export function currentEmail() {
  const session = loadSession();
  return session ? readClaims(session.idToken).email : null;
}

// Returns a valid ID token, renewing it when it is about to expire (tokens last one hour).
export async function getIdToken() {
  const session = loadSession();
  if (!session) return null;
  if (readClaims(session.idToken).exp * 1000 - Date.now() > 60_000) return session.idToken;

  const { AuthenticationResult } = await cognito("InitiateAuth", {
    AuthFlow: "REFRESH_TOKEN_AUTH",
    AuthParameters: { REFRESH_TOKEN: session.refreshToken },
  });
  saveSession({ ...session, idToken: AuthenticationResult.IdToken });
  return AuthenticationResult.IdToken;
}
