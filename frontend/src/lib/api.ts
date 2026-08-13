// frontend/src/lib/api.ts — thin fetch wrapper that authenticates against the
// backend before every call.
//
// The backend requires a JWT bearer token on protected endpoints, but there
// is no login screen yet, so this transparently logs in as a demo admin
// account (see backend/app/api/auth.py) the first time a request needs a
// token, caches it in memory, and re-authenticates once if a call comes
// back 401 (e.g. after the token expires).

const API_BASE = "http://localhost:8000/api/v1";

// Demo-only credentials — matches the fixture accounts in backend/app/api/auth.py.
// Admin is used so every existing endpoint (gps/dashboard/vehicles/weighbridge)
// is reachable without needing a real login UI yet.
const DEMO_CREDENTIALS = { username: "admin", password: "admin123" };

let tokenPromise: Promise<string | null> | null = null;

async function login(): Promise<string | null> {
  try {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(DEMO_CREDENTIALS),
    });
    if (!res.ok) return null;
    const data = await res.json();
    return (data.access_token as string) ?? null;
  } catch {
    return null;
  }
}

function getToken(): Promise<string | null> {
  if (!tokenPromise) tokenPromise = login();
  return tokenPromise;
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = await getToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let res = await fetch(`${API_BASE}${path}`, { ...init, headers });

  if (res.status === 401) {
    tokenPromise = login();
    const retryToken = await tokenPromise;
    if (retryToken) {
      headers.set("Authorization", `Bearer ${retryToken}`);
      res = await fetch(`${API_BASE}${path}`, { ...init, headers });
    }
  }

  return res;
}
