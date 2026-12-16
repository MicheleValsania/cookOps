import { getInitialLang, t as translate } from "../i18n";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000/api/v1")
  .toString()
  .trim();

const ACCESS_TOKEN_KEY = "cookops_access_token";

export function getApiBase(): string {
  return API_BASE;
}

export function getAccessToken(): string {
  return sessionStorage.getItem(ACCESS_TOKEN_KEY) ?? "";
}

export function clearAccessToken(): void {
  sessionStorage.removeItem(ACCESS_TOKEN_KEY);
}

export function getAuthHeaders(): Record<string, string> {
  const accessToken = getAccessToken();
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
}

export type AuthFailureReason =
  | "invalid_credentials"
  | "invalid_invite"
  | "invalid_invitation"
  | "invalid_registration"
  | "account_exists"
  | "registration_disabled"
  | "rate_limited"
  | "offline"
  | "server_error"
  | "invalid_response";

export type AuthResult = { ok: true } | { ok: false; reason: AuthFailureReason };

export type AuthOptions = {
  registrationEnabled: boolean;
  legacyLoginEnabled: boolean;
  emailEnabled: boolean;
};

async function authenticate(path: string, payload: Record<string, string>): Promise<AuthResult> {
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const body = await response.json().catch(() => ({})) as { token?: unknown; code?: unknown };
    if (!response.ok) {
      const code = typeof body.code === "string" ? body.code : "";
      const knownReasons: AuthFailureReason[] = [
        "invalid_invite",
        "invalid_invitation",
        "invalid_registration",
        "account_exists",
        "registration_disabled",
      ];
      if (knownReasons.includes(code as AuthFailureReason)) {
        return { ok: false, reason: code as AuthFailureReason };
      }
      if (response.status === 429) return { ok: false, reason: "rate_limited" };
      // A server failure is not a wrong password: saying so would send people changing passwords for nothing.
      if (response.status >= 500) return { ok: false, reason: "server_error" };
      return { ok: false, reason: "invalid_credentials" };
    }
    if (typeof body.token !== "string" || !body.token) {
      return { ok: false, reason: "invalid_response" };
    }
    sessionStorage.setItem(ACCESS_TOKEN_KEY, body.token);
    localStorage.removeItem("cookops_api_key");
    return { ok: true };
  } catch {
    return { ok: false, reason: "offline" };
  }
}

export async function getAuthOptions(): Promise<AuthOptions> {
  try {
    const response = await fetch(`${API_BASE}/auth/options`);
    if (!response.ok) throw new Error("options_unavailable");
    const body = await response.json() as Record<string, unknown>;
    return {
      registrationEnabled: body.registration_enabled === true,
      legacyLoginEnabled: body.legacy_login_enabled !== false,
      emailEnabled: body.email_enabled === true,
    };
  } catch {
    return { registrationEnabled: false, legacyLoginEnabled: true, emailEnabled: false };
  }
}

export function loginWithAccount(email: string, password: string): Promise<AuthResult> {
  return authenticate("/auth/login", { email, password });
}

export function loginWithLegacyPassword(password: string): Promise<AuthResult> {
  return authenticate("/auth/login", { password });
}

export function registerOrganization(payload: {
  email: string;
  password: string;
  displayName: string;
  organizationName: string;
  inviteCode: string;
}): Promise<AuthResult> {
  return authenticate("/auth/register", {
    email: payload.email,
    password: payload.password,
    display_name: payload.displayName,
    organization_name: payload.organizationName,
    invite_code: payload.inviteCode,
  });
}

export type InvitationInfo = {
  organization: string;
  email: string;
  firstName: string;
  lastName: string;
  role: string;
  accountExists: boolean;
};

export type PublicAuthOutcome<T = void> =
  | { ok: true; value: T }
  | { ok: false; reason: "invalid_link" | "invalid_password" | "rate_limited" | "offline" | "server_error" };

async function publicAuthCall(path: string, init: RequestInit): Promise<{ status: number; body: Record<string, unknown> } | null> {
  try {
    const response = await fetch(`${API_BASE}${path}`, init);
    const body = await response.json().catch(() => ({})) as Record<string, unknown>;
    return { status: response.status, body };
  } catch {
    return null;
  }
}

function publicFailure(result: { status: number; body: Record<string, unknown> } | null): PublicAuthOutcome<never> {
  if (!result) return { ok: false, reason: "offline" };
  if (result.status === 429) return { ok: false, reason: "rate_limited" };
  if (result.status >= 500) return { ok: false, reason: "server_error" };
  if (result.body.code === "invalid_password") return { ok: false, reason: "invalid_password" };
  return { ok: false, reason: "invalid_link" };
}

/** Invitation shown before the person chooses a password (the link is single use). */
export async function getInvitation(token: string): Promise<PublicAuthOutcome<InvitationInfo>> {
  const result = await publicAuthCall(`/auth/invitations/${encodeURIComponent(token)}`, {});
  if (!result || result.status !== 200) return publicFailure(result);
  const body = result.body;
  return {
    ok: true,
    value: {
      organization: String(body.organization ?? ""),
      email: String(body.email ?? ""),
      firstName: String(body.first_name ?? ""),
      lastName: String(body.last_name ?? ""),
      role: String(body.role ?? ""),
      accountExists: body.account_exists === true,
    },
  };
}

export function acceptInvitation(token: string, firstName: string, lastName: string, password: string): Promise<AuthResult> {
  return authenticate("/auth/invitations/accept", { token, first_name: firstName, last_name: lastName, password });
}

const JSON_POST = (payload: Record<string, string>): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(payload),
});

/** Always the same answer whether the account exists or not; tells only if e-mails can be sent. */
export async function requestPasswordReset(email: string, lang: string): Promise<PublicAuthOutcome<{ emailEnabled: boolean }>> {
  const result = await publicAuthCall("/auth/password/forgot", JSON_POST({ email, lang }));
  if (!result || result.status !== 200) return publicFailure(result);
  return { ok: true, value: { emailEnabled: result.body.email_enabled === true } };
}

export async function resetPassword(token: string, password: string): Promise<PublicAuthOutcome<{ email: string }>> {
  const result = await publicAuthCall("/auth/password/reset", JSON_POST({ token, password }));
  if (!result || result.status !== 200) return publicFailure(result);
  return { ok: true, value: { email: String(result.body.email ?? "") } };
}

export async function loginWithPassword(password: string): Promise<void> {
  const result = await loginWithLegacyPassword(password);
  if (!result.ok) throw new Error(result.reason);
}

export async function apiFetch(path: string, init: RequestInit = {}, includeJson = true): Promise<Response> {
  const headers = new Headers(init.headers ?? {});
  Object.entries(getAuthHeaders()).forEach(([name, value]) => headers.set(name, value));
  if (includeJson && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  // Only 401 means the session is no longer valid. A 403 is a refusal of one action: reloading the page
  // there would sign the person out and lose what they were typing.
  if (response.status === 401 && getAccessToken()) {
    clearAccessToken();
    window.location.reload();
  }
  if (response.status === 403) return explainRoleRefusal(response);
  return response;
}

// A refusal because of the person's role carries the server's English detail: every screen shows the
// detail, so it is replaced here, once, by the sentence in the person's language.
async function explainRoleRefusal(response: Response): Promise<Response> {
  const body = await response.clone().json().catch(() => null) as Record<string, unknown> | null;
  if (!body || body.code !== "role_forbidden") return response;
  const detail = translate(getInitialLang(), "error.roleForbidden");
  return new Response(JSON.stringify({ ...body, detail }), {
    status: response.status,
    statusText: response.statusText,
    headers: response.headers,
  });
}
