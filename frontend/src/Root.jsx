import React, { useEffect, useState } from 'react';
import Dashboard from './App';
import Account from './components/Account';
import { apiFetch, hasToken, send, setToken } from './auth';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8001';

function Login({ onSignedIn }) {
  const [username, setUsername] = useState(''), [password, setPassword] = useState('');
  const [error, setError] = useState(''), [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault();
    setBusy(true); setError('');
    try {
      const result = await send(`${API}/api/auth/login`, { username, password });
      setToken(result.token); onSignedIn(result.user);
    } catch (e) { setError(e.message); setBusy(false); }
  }
  return <main className="page login-page"><form className="login-box" onSubmit={submit}>
    <div className="brand"><span className="brand-mark">◆</span> N S E <b>500</b></div>
    <p className="note">Sign in to see the research dashboard.</p>
    <label><span>Username</span><input value={username} onChange={e => setUsername(e.target.value)} autoComplete="username" autoCapitalize="none" required autoFocus /></label>
    <label><span>Password</span><input type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete="current-password" required /></label>
    {error && <div className="error" role="alert">{error}</div>}
    <button className="secondary-btn" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
    <p className="note">Research only. Not investment advice.</p>
  </form></main>;
}

export default function Root() {
  const [user, setUser] = useState(null), [checking, setChecking] = useState(hasToken()), [account, setAccount] = useState(false), [accountMode, setAccountMode] = useState('settings');
  const [problem, setProblem] = useState('');

  async function check() {
    setProblem(''); setChecking(true);
    try {
      const response = await apiFetch(`${API}/api/auth/me`);
      if (response.ok) setUser(await response.json());
      else if (response.status !== 401) setProblem('The server is not ready.');
    } catch { setProblem('Cannot reach the server.'); }
    setChecking(false);
  }
  useEffect(() => {
    const out = () => { setUser(null); setAccount(false); };
    window.addEventListener('signed-out', out);
    if (hasToken()) check();
    return () => window.removeEventListener('signed-out', out);
  }, []);

  async function signOut() {
    try { await send(`${API}/api/auth/logout`); } catch { /* sign out here anyway */ }
    setToken(''); setUser(null); setAccount(false);
  }

  if (checking) return <main className="page login-page"><p className="note">Loading…</p></main>;
  if (problem) return <main className="page login-page"><div className="login-box"><div className="error">{problem}</div><button className="secondary-btn" onClick={check}>Try again</button></div></main>;
  if (!user) return <Login onSignedIn={setUser} />;
  if (account) return <Account api={API} user={user} showAdmin={accountMode === 'admin'} onBack={() => setAccount(false)} />;
  return <Dashboard user={user} onAccount={() => { setAccountMode('settings'); setAccount(true); }} onAdmin={() => { setAccountMode('admin'); setAccount(true); }} onSignOut={signOut} />;
}
