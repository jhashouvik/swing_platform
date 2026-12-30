import React, { useEffect, useState } from 'react';
import { apiFetch, send } from '../auth';

const when = value => value ? new Date(value).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—';

function device(agent = '') {
  const browser = /Edg\//.test(agent) ? 'Edge' : /Chrome\//.test(agent) ? 'Chrome' : /Firefox\//.test(agent) ? 'Firefox' : /Safari\//.test(agent) ? 'Safari' : 'Other';
  const system = /Android/.test(agent) ? 'Android' : /iPhone|iPad/.test(agent) ? 'iOS' : /Windows/.test(agent) ? 'Windows' : /Mac OS/.test(agent) ? 'Mac' : /Linux/.test(agent) ? 'Linux' : '';
  return system ? `${browser} on ${system}` : browser;
}

export default function Account({ api, user, showAdmin = false, onBack }) {
  const admin = user.role === 'admin' && showAdmin;
  const [users, setUsers] = useState([]), [logins, setLogins] = useState([]);
  const [fresh, setFresh] = useState({ username: '', password: '', role: 'user' });
  const [pass, setPass] = useState({ current: '', new: '' });
  const [error, setError] = useState(''), [notice, setNotice] = useState('');

  async function load() {
    if (!admin) return;
    const [a, b] = await Promise.all([apiFetch(`${api}/api/admin/users`), apiFetch(`${api}/api/admin/logins`)]);
    if (a.ok) setUsers(await a.json());
    if (b.ok) setLogins(await b.json());
  }
  useEffect(() => { load().catch(e => setError(e.message)); }, []);

  async function act(path, body, done) {
    setError(''); setNotice('');
    try { await send(`${api}${path}`, body); setNotice(done); await load(); return true; }
    catch (e) { setError(e.message); return false; }
  }

  async function addUser(event) {
    event.preventDefault();
    if (await act('/api/admin/users', fresh, `User ${fresh.username} added.`)) setFresh({ username: '', password: '', role: 'user' });
  }

  function reset(name) {
    const password = window.prompt(`New password for ${name} (8 or more characters)`);
    if (password) act(`/api/admin/users/${name}`, { password }, `Password changed for ${name}.`);
  }

  async function changeOwn(event) {
    event.preventDefault();
    if (await act('/api/auth/password', pass, 'Your password was changed.')) setPass({ current: '', new: '' });
  }

  return <main className="page"><header className="nav"><div className="brand"><span className="brand-mark">◆</span> N S E <b>500</b></div>
    <div className="nav-right"><span className="account-page-label">{admin ? 'Admin console' : 'Account settings'}</span><button className="plain-btn" onClick={onBack}>Back to dashboard</button></div></header>
    <section className="content">
      {error && <div className="error" role="alert">{error}</div>}
      {notice && <div className="task-status" role="status">{notice}</div>}
      {admin && <>
        <section className="board backtest-result"><h2>User management</h2>
          <p className="note"><b>Admin</b>: everything, including running scans and backtests and managing users. <b>User</b>: views the dashboard and runs their own simulation.</p>
          <form className="sim-form" onSubmit={addUser}>
            <label><span>Username</span><input value={fresh.username} onChange={e => setFresh({ ...fresh, username: e.target.value })} autoComplete="off" required minLength={3} /></label>
            <label><span>Password</span><input type="password" value={fresh.password} onChange={e => setFresh({ ...fresh, password: e.target.value })} autoComplete="new-password" required minLength={8} /></label>
            <label><span>Role</span><select value={fresh.role} onChange={e => setFresh({ ...fresh, role: e.target.value })}><option value="user">User</option><option value="admin">Admin</option></select></label>
            <button className="secondary-btn">Add user</button>
          </form>
          <div className="table-wrap"><table><thead><tr><th>Username</th><th>Role</th><th>Status</th><th>Added</th><th>Actions</th></tr></thead>
            <tbody>{users.map(u => {
              const own = u.username === user.username;
              return <tr key={u.username}><td><b>{u.username}</b></td>
                <td><select aria-label={`Role of ${u.username}`} value={u.role} disabled={own} onChange={e => act(`/api/admin/users/${u.username}`, { role: e.target.value }, `${u.username} is now ${e.target.value}.`)}><option value="user">User</option><option value="admin">Admin</option></select></td>
                <td><span className={`badge ${u.active ? 'target' : 'stop_loss'}`}>{u.active ? 'Active' : 'Disabled'}</span></td>
                <td>{when(u.created_at)}</td>
                <td>{own ? 'You' : <><button className="link-btn" onClick={() => act(`/api/admin/users/${u.username}`, { active: !u.active }, `${u.username} ${u.active ? 'disabled' : 'enabled'}.`)}>{u.active ? 'Disable' : 'Enable'}</button>
                  <button className="link-btn" onClick={() => reset(u.username)}>Reset password</button></>}</td>
              </tr>;
            })}</tbody></table></div>
        </section>
        <section className="board backtest-result"><h2>Login history</h2>
          <p className="note">The latest 200 sign-in attempts.</p>
          <div className="table-wrap"><table><thead><tr><th>Time</th><th>Username</th><th>Result</th><th>IP address</th><th>Device</th></tr></thead>
            <tbody>{logins.map((l, i) => <tr key={i}><td>{when(l.at)}</td><td>{l.username}</td>
              <td><span className={`badge ${l.success ? 'target' : 'stop_loss'}`}>{l.success ? 'Signed in' : `Failed: ${l.reason}`}</span></td>
              <td>{l.ip || '—'}</td><td title={l.user_agent}>{device(l.user_agent)}</td></tr>)}</tbody></table></div>
        </section>
      </>}
      <section className="board backtest-result"><h2>Change your password</h2>
        <form className="sim-form" onSubmit={changeOwn}>
          <label><span>Current password</span><input type="password" value={pass.current} onChange={e => setPass({ ...pass, current: e.target.value })} autoComplete="current-password" required /></label>
          <label><span>New password</span><input type="password" value={pass.new} onChange={e => setPass({ ...pass, new: e.target.value })} autoComplete="new-password" required minLength={8} /></label>
          <button className="secondary-btn">Change password</button>
        </form>
      </section>
    </section></main>;
}
