import React, { useEffect, useState } from 'react';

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
  if (!report.next_orders?.length) return null;
  const start = report.request.start_date;
  const line = o => <li key={o.symbol}><b>{o.symbol}</b>: only if it opens between {exact(o.entry_low)} and {exact(o.entry_high)}</li>;
  const backups = report.next_orders.filter(o => o.backup);
  return <>
    <h3>Orders for the first open after {day(report.orders_from)}</h3>
    <p className="note">Picked from the {day(report.orders_from)} close.{start && report.sessions_done === 0 && ` Your first buy day is ${day(start)}. If there is a trading day between these two dates, press Start again after its close to get newer picks.`} If that day has already opened, press Start again once its closing prices are in (after 4 pm) to see what was bought.</p>
    <ul>{report.next_orders.filter(o => !o.backup).map(line)}</ul>
    {backups.length > 0 && <><p className="note">If one opens outside its range, take the next of these:</p><ul>{backups.map(line)}</ul></>}
    <p className="note">If none opens in range, the money stays in cash and the next day's new picks are tried.</p>
  </>;
}

function Result({ report }) {
  const s = report.summary;
  const tiles = [['Invested', money(s.invested)], ['Value now', money(s.final_value), tone(s.profit)],
    ['Profit / loss', `${money(s.profit)} (${s.return_pct}%)`, tone(s.profit)], ['After tax', money(s.after_tax_value)],
    ['Charges paid', money(s.charges)], ['Win rate', s.win_rate_pct == null ? '—' : `${s.win_rate_pct}% of ${s.sold}`],
    ['Biggest fall', `${s.max_drawdown_pct}%`], ['NIFTY 50 same days', report.nifty_return_pct == null ? '—' : `${report.nifty_return_pct}%`, tone(report.nifty_return_pct)]];
  return <>
    <p className="note">{report.period_start ? <>{day(report.period_start)} to {day(report.period_end)} · </> : 'No session has finished yet · '}
      {report.sessions_done} of {report.sessions_planned} trading days · split {report.weights.join(' : ')} · {report.published_days} day(s) used picks shown to you, {report.rebuilt_days} rebuilt from past prices.
      {!report.complete && ' Not finished: press Start again with the same start date after a later market close to move it forward.'}</p>
    <div className="backtest-grid sim-tiles">{tiles.map(([label, value, cls]) => <div key={label}><small>{label}</small><b className={cls || ''}>{value}</b></div>)}</div>
    <ValueChart curve={report.curve} invested={s.invested} />
    <Orders report={report} />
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
  const [form, setForm] = useState(saved), [report, setReport] = useState(null);
  const [busy, setBusy] = useState(''), [error, setError] = useState(''), [running, setRunning] = useState(false), [notice, setNotice] = useState('');

  const loadLatest = async () => {
    const response = await fetch(`${api}/api/simulation/latest`);
    if (response.ok) { const payload = await response.json(); if (payload.summary) setReport(payload); }
  };
  const status = async () => (await fetch(`${api}/api/tasks/status`)).json();

  async function watch(isStopped) {
    while (!isStopped()) {
      const state = await status();
      if (state.task !== 'simulation') { setBusy(''); setRunning(false); return; }
      setRunning(state.running);
      if (!state.running) {
        setBusy('');
        if (state.status === 'cancelled') { setNotice('Simulation cancelled. Nothing from that run was saved.'); await loadLatest(); }
        else if (state.status === 'failed') setError(state.error || 'The simulation failed');
        else if (state.result) setReport(state.result);
        return;
      }
      setBusy(state.message);
      await new Promise(resolve => setTimeout(resolve, 2000));
    }
  }

  // Show the last saved result, and pick up a run that is still going after a tab switch.
  useEffect(() => {
    let stopped = false;
    loadLatest().then(() => watch(() => stopped)).catch(e => setError(e.message));
    return () => { stopped = true; };
  }, []);

  async function start(event) {
    event.preventDefault();
    setError(''); setNotice(''); setBusy('Starting');
    try { localStorage.setItem('simulation', JSON.stringify(form)); } catch { /* not essential */ }
    try {
      const body = { ...form, amount: Number(form.amount), stocks: Number(form.stocks), days: Number(form.days),
        brokerage: Number(form.brokerage), slippage_pct: Number(form.slippage_pct), start_date: form.start_date || null };
      const response = await fetch(`${api}/api/simulation/run`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const payload = await response.json();
      if (!response.ok) throw new Error(Array.isArray(payload.detail) ? payload.detail.map(d => `${d.loc?.slice(1).join(' ')} ${d.msg.replace('Value error, ', '')}`.trim()).join('. ') : payload.detail || 'Could not start');
      setReport(null);
      await watch(() => false);
    } catch (e) { setError(e.message); setBusy(''); }
  }

  async function post(path) {
    const response = await fetch(`${api}${path}`, { method: 'POST' });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || 'Request failed');
  }

  async function cancel() {
    try { await post('/api/simulation/cancel'); setBusy('Cancelling'); } catch (e) { setError(e.message); }
  }

  async function clear() {
    if (!window.confirm('Delete this simulation result and reset the form?')) return;
    setError(''); setNotice('');
    try {
      await post('/api/simulation/clear');
      setReport(null); setForm(DEFAULTS);
      try { localStorage.removeItem('simulation'); } catch { /* not essential */ }
      setNotice('Simulation cleared.');
    } catch (e) { setError(e.message); }
  }

  const field = (name, label, props) => <label key={name}><span>{label}</span>
    <input value={form[name]} onChange={e => setForm({ ...form, [name]: e.target.value })} {...props} /></label>;

  return <section className="backtest-result">
    <h2>Invest simulation</h2>
    <p className="note">Paper money only. It buys the top picks, sells at target, stop or time limit, and puts the money into the next picks. Buying uses the picks from the previous trading day's close. To redo, change the numbers and press Start.</p>
    <form className="sim-form" onSubmit={start}>
      {field('amount', 'Amount to invest', { type: 'number', min: 5000, max: 10000000, required: true })}
      {field('stocks', 'Stocks at a time', { type: 'number', min: 1, max: 10, required: true })}
      {field('split', 'Split (blank = equal)', { placeholder: '60:40' })}
      {field('days', 'Trading days', { type: 'number', min: 1, max: 60, required: true })}
      {field('start_date', 'First buy day (blank = past days)', { type: 'date' })}
      {field('brokerage', 'Brokerage per order', { type: 'number', min: 0, max: 500, step: 'any', required: true })}
      {field('slippage_pct', 'Slippage %', { type: 'number', min: 0, max: 1, step: 'any', required: true })}
      <button className="secondary-btn" disabled={Boolean(busy)}>{busy ? 'Working…' : 'Start'}</button>
      {running && <button type="button" className="plain-btn" onClick={cancel}>Cancel</button>}
      {!busy && <button type="button" className="plain-btn" onClick={clear}>Clear</button>}
    </form>
    {busy && <div className="task-status"><b>Simulation:</b> {busy}</div>}
    {error && <div className="error">{error}</div>}
    {notice && <div className="task-status" role="status">{notice}{report && ' The result below is from an earlier run.'}</div>}
    {report ? <Result report={report} /> : !busy && <p className="note">Set your numbers and press Start. The first run can take a few minutes.</p>}
  </section>;
}
