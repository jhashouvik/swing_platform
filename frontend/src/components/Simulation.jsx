import React, { useEffect, useState } from 'react';
import { apiFetch } from '../auth';
import DatePicker from './DatePicker';

const money = value => value == null ? '—' : Math.round(value).toLocaleString('en-IN');
const exact = value => value == null ? '—' : Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2 });
const day = value => value ? new Date(`${value}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' }) : '—';
const reasons = { target: 'Target hit', stop_loss: 'Stop loss hit', time_exit: 'Time limit', signal_exit: 'Sold on bounce' };
const tone = value => value == null || value === 0 ? '' : value < 0 ? 'loss' : 'gain';
const DEFAULTS = { amount: '50000', stocks: '2', split: '', days: '15', start_date: '', brokerage: '20', slippage_pct: '0.05' };

function saved() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem('simulation') || '{}') }; } catch { return DEFAULTS; }
}

function ValueChart({ curve, invested }) {
  if (curve.length < 2) return null;
  const values = [invested, ...curve.map(p => p.value)];
  const low = Math.min(...values), high = Math.max(...values), span = high - low || 1;
  const x = i => (i / (values.length - 1)) * 600, y = v => 110 - ((v - low) / span) * 100;
  return <figure className="sim-chart">
    <figcaption>Portfolio value · high {money(high)} · low {money(low)} · dashed line is the amount invested</figcaption>
    <svg viewBox="0 0 600 120" preserveAspectRatio="none" role="img" aria-label="Portfolio value by day">
      <line x1="0" x2="600" y1={y(invested)} y2={y(invested)} className="base" />
      <polyline points={values.map((v, i) => `${x(i)},${y(v)}`).join(' ')} />
    </svg>
  </figure>;
}

function Orders({ report }) {
  if (report.mode !== 'forward' || report.complete) return null;
  const line = o => <li key={o.symbol}><b>{o.symbol}</b>: only if it opens between {exact(o.entry_low)} and {exact(o.entry_high)}</li>;
  if (report.status === 'waiting_for_picks') return <div className="sim-status">
    <b>Waiting for picks. Nothing to buy yet.</b>
    <p>The picks for {day(report.buy_date)} come from the {day(report.signal_date)} close, saved by the daily scan after 4 pm. Press Update after that.</p>
  </div>;
  const main = report.next_orders.filter(o => !o.backup), backups = report.next_orders.filter(o => o.backup);
  return <div className="sim-status">
    <b>Buy at the {day(report.buy_date)} open</b>
    <p>Picked from the {day(report.signal_date)} close.</p>
    {main.length === 0 ? <p>No new buy: every slot is taken, or no stock qualified.</p> : <ul>{main.map(line)}</ul>}
    {backups.length > 0 && <><p>If one opens outside its range, take the next of these:</p><ul>{backups.map(line)}</ul></>}
    <p>If none opens in range, the money stays in cash. Press Update after {day(report.buy_date)} closes to see what was bought.</p>
  </div>;
}

function Result({ report }) {
  const s = report.summary;
  const tiles = [['Invested', money(s.invested)], ['Value now', money(s.final_value), tone(s.profit)],
    ['Profit / loss', `${money(s.profit)} (${s.return_pct}%)`, tone(s.profit)], ['After tax', money(s.after_tax_value)],
    ['Charges paid', money(s.charges)], ['Win rate', s.win_rate_pct == null ? '—' : `${s.win_rate_pct}% of ${s.sold}`],
    ['Biggest fall', `${s.max_drawdown_pct}%`], ['NIFTY 50 same days', report.nifty_return_pct == null ? '—' : `${report.nifty_return_pct}%`, tone(report.nifty_return_pct)]];
  return <>
    <p className="note">
      {report.mode === 'forward' ? <>Started for {day(report.request.start_date)} · </> : <>History replay, not orders you could place now · {day(report.period_start)} to {day(report.period_end)} · </>}
      {report.sessions_done} of {report.sessions_planned} trading days · split {report.weights.join(' : ')}
      {report.mode === 'replay' && <> · {report.published_days} day(s) used picks shown to you, {report.rebuilt_days} rebuilt from past prices</>}
      {report.complete && ' · finished'}
    </p>
    {report.no_pick_days?.length > 0 && <p className="note">No picks were saved in time for {report.no_pick_days.map(day).join(', ')}, so nothing was bought then.</p>}
    {report.live && <div className="sim-status"><b>Live view · provisional · updated {new Date(report.updated_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</b>
      <p>Today's trading is included using current prices, which may be delayed. Nothing is saved. Press Update after 4 pm for the final result.</p></div>}
    {!report.live && <Orders report={report} />}
    <div className="backtest-grid sim-tiles">{tiles.map(([label, value, cls]) => <div key={label}><small>{label}</small><b className={cls || ''}>{value}</b></div>)}</div>
    <ValueChart curve={report.curve} invested={s.invested} />
    <h3>Still holding</h3>
    {report.holdings.length === 0 ? <p className="note">Nothing. All money is in cash.</p> : <div className="table-wrap"><table>
      <thead><tr><th>Symbol</th><th>Shares</th><th>Bought</th><th>Buy price</th><th>Last price</th><th>Target</th><th>Stop</th><th>If sold now</th></tr></thead>
      <tbody>{report.holdings.map(h => <tr key={h.symbol}><td><b>{h.symbol}</b></td><td>{h.quantity}</td><td>{day(h.buy_date)}</td><td>{exact(h.buy_price)}</td><td>{exact(h.last_price)}</td><td>{exact(h.target)}</td><td>{exact(h.stop)}</td><td className={tone(h.pnl_if_sold)}>{money(h.pnl_if_sold)}</td></tr>)}</tbody>
    </table></div>}
    <h3>Trade log</h3>
    {report.events.length === 0 ? <p className="note">No trades yet. No pick qualified or no session has finished.</p> : <div className="table-wrap"><table>
      <thead><tr><th>Date</th><th>Action</th><th>Symbol</th><th>Shares</th><th>Price</th><th>Charges</th><th>Profit / loss</th><th>Cash left</th><th>Why</th></tr></thead>
      <tbody>{report.events.map((e, i) => <tr key={i}>
        <td>{day(e.date)}</td><td><span className={`badge ${e.action === 'buy' ? 'live' : e.reason || ''}`}>{{ buy: 'Buy', sell: 'Sell', skip: 'Not bought' }[e.action]}</span></td>
        <td><b>{e.symbol}</b></td><td>{e.quantity ?? '—'}</td><td>{exact(e.price)}</td><td>{exact(e.charges)}</td>
        <td className={tone(e.pnl)}>{e.pnl == null ? '—' : money(e.pnl)}</td><td>{money(e.cash)}</td><td>{e.note || reasons[e.reason] || ''}</td>
      </tr>)}</tbody>
    </table></div>}
    <p className="note">Charges: your brokerage on every order, STT, exchange and SEBI fees, stamp duty, GST and a 15.34 depository charge per sale. Tax is estimated at 20.8% of any profit. Past results do not predict future ones.</p>
  </>;
}

export default function Simulation({ api }) {
  const [form, setForm] = useState(saved), [reports, setReports] = useState({}), [calendar, setCalendar] = useState(null);
  const [mode, setMode] = useState('forward');
  const [busy, setBusy] = useState(''), [error, setError] = useState(''), [running, setRunning] = useState(false), [notice, setNotice] = useState('');
  const report = reports[mode];
  const keep = result => setReports(all => ({ ...all, [result.mode]: result }));

  // While the market is open, show the running simulation at current prices, refreshed every minute.
  const [live, setLive] = useState(null);
  const running_forward = mode === 'forward' && report && !report.complete && !busy;
  useEffect(() => {
    setLive(null);
    if (!running_forward) return undefined;
    let timer, stopped = false;
    async function refresh() {
      try {
        const response = await apiFetch(`${api}/api/simulation/live`);
        if (response.ok) { const payload = await response.json(); if (!stopped) setLive(payload); }
      } catch { /* keep the last values and try again */ }
      if (!stopped) timer = setTimeout(refresh, 60000);
    }
    refresh();
    return () => { stopped = true; clearTimeout(timer); };
  }, [running_forward, reports.forward?.created_at]);
  const shown = running_forward && live?.live ? live.report : report;

  const loadCalendar = async () => {
    const response = await apiFetch(`${api}/api/simulation/calendar`);
    if (!response.ok) return;
    const next = await response.json();
    setCalendar(next);
    // A day chosen earlier may have passed by now.
    setForm(f => (!f.start_date || f.start_date < next.earliest ? { ...f, start_date: next.earliest } : f));
  };
  const loadLatest = async () => {
    for (const kind of ['forward', 'replay']) {
      const response = await apiFetch(`${api}/api/simulation/latest?mode=${kind}`);
      if (response.ok) { const payload = await response.json(); if (payload.summary) keep(payload); }
    }
  };
  const status = async () => (await apiFetch(`${api}/api/tasks/status`)).json();

  async function watch(isStopped) {
    while (!isStopped()) {
      const state = await status();
      if (state.task !== 'simulation') { setBusy(''); setRunning(false); return; }
      setRunning(state.running);
      if (!state.running) {
        setBusy('');
        if (state.status === 'cancelled') { setNotice('Paper trade cancelled. Nothing from that run was saved.'); await loadLatest(); }
        else if (state.status === 'failed') setError(state.error || 'The paper trade failed');
        else if (state.result) keep(state.result);
        return;
      }
      setBusy(state.message);
      await new Promise(resolve => setTimeout(resolve, 2000));
    }
  }

  // Show the saved results, and pick up a run that is still going after a tab switch.
  useEffect(() => {
    let stopped = false;
    loadCalendar().then(loadLatest).then(() => watch(() => stopped)).catch(e => setError(e.message));
    return () => { stopped = true; };
  }, []);

  async function post(path, body) {
    const response = await apiFetch(`${api}${path}`, { method: 'POST', ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    const payload = await response.json();
    if (!response.ok) throw new Error(Array.isArray(payload.detail) ? payload.detail.map(d => `${d.loc?.slice(1).join(' ')} ${d.msg.replace('Value error, ', '')}`.trim()).join('. ') : payload.detail || 'Request failed');
  }

  async function run(request) {
    setError(''); setNotice(''); setBusy('Starting');
    try { await request(); await watch(() => false); }
    catch (e) { setError(e.message); setBusy(''); await loadCalendar().catch(() => {}); }
  }

  function start(event) {
    event.preventDefault();
    if (mode === 'forward' && report && !window.confirm('This replaces the running paper trade shown below. Use Update to move it forward instead. Start a new one?')) return;
    try { localStorage.setItem('simulation', JSON.stringify(form)); } catch { /* not essential */ }
    const body = { ...form, amount: Number(form.amount), stocks: Number(form.stocks), days: Number(form.days),
      brokerage: Number(form.brokerage), slippage_pct: Number(form.slippage_pct), start_date: mode === 'forward' ? form.start_date || null : null };
    run(() => post('/api/simulation/run', body));
  }

  async function cancel() {
    try { await post('/api/simulation/cancel'); setBusy('Cancelling'); } catch (e) { setError(e.message); }
  }

  async function clear() {
    if (!window.confirm('Delete this paper trade result and reset the form?')) return;
    setError(''); setNotice('');
    try {
      await post(`/api/simulation/clear?mode=${mode}`);
      setReports(all => ({ ...all, [mode]: undefined }));
      setForm({ ...DEFAULTS, start_date: calendar?.earliest || '' });
      try { localStorage.removeItem('simulation'); } catch { /* not essential */ }
      setNotice('Paper trade cleared.');
    } catch (e) { setError(e.message); }
  }

  const field = (name, label, props) => <label key={name}><span>{label}</span>
    <input value={form[name]} onChange={e => setForm({ ...form, [name]: e.target.value })} {...props} /></label>;

  return <section className="backtest-result">
    <h2>Paper trade</h2>
    <div className="tabs filter">{[['forward', 'Start from a date'], ['replay', 'Replay past days']].map(([key, text]) =>
      <button type="button" key={key} className={mode === key ? 'tab active' : 'tab'} onClick={() => { setMode(key); setError(''); setNotice(''); }}>{text}</button>)}</div>
    <p className="note">{mode === 'forward'
      ? "Paper money only. Buys on your first buy day using the picks from the close before it, then sells and reinvests as new picks arrive."
      : "Paper money only. Shows how the amount would have done over the latest trading days. This is history, not something you can buy now."}</p>
    <form className="sim-form" onSubmit={start}>
      {field('amount', 'Amount to invest', { type: 'number', min: 5000, max: 10000000, required: true })}
      {field('stocks', 'Stocks at a time', { type: 'number', min: 1, max: 10, required: true })}
      {field('split', 'Split (blank = equal)', { placeholder: '60:40' })}
      {field('days', 'Trading days', { type: 'number', min: 1, max: 60, required: true })}
      {mode === 'forward' && <div className="sim-field"><span>First buy day</span>
        <DatePicker value={form.start_date} calendar={calendar} onChange={start_date => setForm(f => ({ ...f, start_date }))} /></div>}
      {field('brokerage', 'Brokerage per order', { type: 'number', min: 0, max: 500, step: 'any', required: true })}
      {field('slippage_pct', 'Slippage %', { type: 'number', min: 0, max: 1, step: 'any', required: true })}
      <button className="secondary-btn" disabled={Boolean(busy) || (mode === 'forward' && !calendar)}>{busy ? 'Working…' : mode === 'forward' ? 'Start new' : 'Replay'}</button>
      {mode === 'forward' && report && !report.complete && !busy && <button type="button" className="plain-btn" onClick={() => run(() => post('/api/simulation/update'))}>Update</button>}
      {running && <button type="button" className="plain-btn" onClick={cancel}>Cancel</button>}
      {!busy && <button type="button" className="plain-btn" onClick={clear}>Clear</button>}
    </form>
    {busy && <div className="task-status"><b>Paper trade:</b> {busy}</div>}
    {error && <div className="error">{error}</div>}
    {notice && <div className="task-status" role="status">{notice}{report && ' The result below is from an earlier run.'}</div>}
    {running_forward && live?.reason && <p className="note">Live view: {live.reason}</p>}
    {report ? <Result report={shown} /> : !busy && <p className="note">Set your numbers and press {mode === 'forward' ? 'Start new' : 'Replay'}.{mode === 'replay' && ' It can take a few minutes.'}</p>}
  </section>;
}
