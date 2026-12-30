const KEY = 'session-token';
let token = '';
try { token = localStorage.getItem(KEY) || ''; } catch { /* stay signed out after a reload */ }

export const hasToken = () => Boolean(token);

export function setToken(value) {
  token = value || '';
  try { token ? localStorage.setItem(KEY, token) : localStorage.removeItem(KEY); } catch { /* memory only */ }
}

// Adds the sign-in token, and returns to the login page when the server no longer accepts it.
export async function apiFetch(url, options = {}) {
  const sent = token;
  const response = await fetch(url, { ...options, headers: { ...options.headers, ...(sent && { Authorization: `Bearer ${sent}` }) } });
  if (response.status === 401 && sent && sent === token && !url.includes('/api/auth/login')) {
    setToken('');
    window.dispatchEvent(new Event('signed-out'));
  }
  return response;
}

export async function send(url, body) {
  const response = await apiFetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof payload.detail === 'string' ? payload.detail : 'Request failed');
  return payload;
}
