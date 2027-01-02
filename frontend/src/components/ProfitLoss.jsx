import React, { useEffect, useRef, useState } from 'react';
import { apiFetch } from '../auth';

const rupees = value => Number(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const key = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const pretty = value => new Date(`${value}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
const reasons = { target: 'Target hit', stop_loss: 'Stop loss hit', time_exit: 'Time limit', signal_exit: 'Sold on bounce' };

// The latest 12 months, each as its own block of weeks (columns) by weekday (rows).
function lastTwelveMonths(today) {
  return Array.from({ length: 12 }, (_, i) => {
    const first = new Date(today.getFullYear(), today.getMonth() - 11 + i, 1);
    const count = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
    const cells = Array(first.getDay()).fill(null);
    for (let d = 1; d <= count; d++) cells.push(key(new Date(first.getFullYear(), first.getMonth(), d)));
    return { name: first.toLocaleDateString('en-IN', { month: 'short' }).toUpperCase(), id: key(first), cells };
  });
}

// Streaks count profit days in a row among days that had a sale; days without one do not break them.
function streaks(days) {
  let run = [], longest = [];
  for (const day of days) {
    run = day.pnl > 0 ? [...run, day.date] : [];
    if (run.length > longest.length) longest = run;
  }
  return { current: run, longest };
}

export default function ProfitLoss({ api }) {
  const [trades, setTrades] = useState(null), [error, setError] = useState(''), [chosen, setChosen] = useState(null);
  const scroller = useRef(null);
  useEffect(() => {
    let timer, stopped = false;
    async function refresh() {
      try {
        const response = await apiFetch(`${api}/api/pnl`);
        if (!response.ok) throw new Error('Could not load profit and loss.');
        const payload = await response.json();
        if (!stopped) { setTrades(payload.trades); setError(''); }
      } catch (e) { if (!stopped) setError(e.message); }
      if (!stopped) timer = setTimeout(refresh, 300000);
    }
    refresh();
    return () => { stopped = true; clearTimeout(timer); };
  }, [api]);
  // On a narrow screen, start at the latest month.
  useEffect(() => { if (scroller.current) scroller.current.scrollLeft = scroller.current.scrollWidth; }, [trades !== null]);

  if (!trades) return <section className="backtest-result"><p className="note">{error || 'Loading…'}</p></section>;
  const byDay = {};
  for (const t of trades) (byDay[t.date] ||= { date: t.date, pnl: 0, trades: [] }).trades.push(t), byDay[t.date].pnl += t.pnl;
  const days = Object.values(byDay).sort((a, b) => a.date.localeCompare(b.date));
  const biggest = Math.max(...days.map(d => Math.abs(d.pnl)), 1);
  const shade = d => d.pnl === 0 ? 'even' : `${d.pnl > 0 ? 'up' : 'down'}${Math.min(3, Math.ceil(Math.abs(d.pnl) / biggest * 3))}`;
  const { current, longest } = streaks(days);
  const best = days.filter(d => d.pnl > 0).sort((a, b) => b.pnl - a.pnl)[0];
  const total = days.reduce((sum, d) => sum + d.pnl, 0);
  const span = run => run.length ? (run.length > 1 ? `${pretty(run[0])} – ${pretty(run[run.length - 1])}` : pretty(run[0])) : '—';
  const picked = chosen && byDay[chosen];

  return <section className="backtest-result">
    <h2>Daily profit and loss</h2>
    <p className="note">Paper trades from your <b>Start from a date</b> simulation, on picks that were really shown. A day is coloured only when something was sold, after charges. It fills by itself after market close.</p>
    {error && <div className="error">{error}</div>}
    <div className="backtest-grid">
      <div><small>Current profit streak</small><b>{current.length} days</b><small>{span(current)}</small></div>
      <div><small>Longest profit streak</small><b>{longest.length} days</b><small>{span(longest)}</small></div>
      <div><small>Most profitable day</small><b className={best ? 'gain' : ''}>{best ? rupees(best.pnl) : '—'}</b><small>{best ? pretty(best.date) : '—'}</small></div>
      <div><small>Total booked</small><b className={total > 0 ? 'gain' : total < 0 ? 'loss' : ''}>{days.length ? rupees(total) : '—'}</b><small>{days.length} days with a sale</small></div>
    </div>
    <div className="pnl-scroll" ref={scroller}>{lastTwelveMonths(new Date()).map(month => <div className="pnl-month" key={month.id}>
      <div className="pnl-grid">{month.cells.map((date, i) => {
        if (!date) return <span key={i} />;
        const day = byDay[date];
        if (!day) return <span key={date} className="pnl-cell" title={pretty(date)} />;
        const label = `${pretty(date)}: ${day.pnl > 0 ? 'profit' : day.pnl < 0 ? 'loss' : 'even'} ${rupees(Math.abs(day.pnl))}`;
        return <button type="button" key={date} className={`pnl-cell ${shade(day)}${chosen === date ? ' chosen' : ''}`} title={label} aria-label={label} onClick={() => setChosen(date)} />;
      })}</div>
      <small>{month.name}</small>
    </div>)}</div>
    {days.length === 0 && <p className="note">Nothing sold yet. Start a simulation from a date in the <b>Simulation</b> tab.</p>}
    {picked ? <>
      <h3>{pretty(picked.date)} · <span className={picked.pnl < 0 ? 'loss' : 'gain'}>{rupees(picked.pnl)}</span></h3>
      <div className="table-wrap"><table>
        <thead><tr><th>Symbol</th><th>Shares</th><th>Buy price</th><th>Sell price</th><th>Why sold</th><th>Profit / loss</th></tr></thead>
        <tbody>{picked.trades.map(t => <tr key={t.symbol}><td><b>{t.symbol}</b></td><td>{t.quantity}</td><td>{t.buy_price == null ? '—' : rupees(t.buy_price)}</td><td>{rupees(t.price)}</td><td>{reasons[t.reason] || t.reason}</td><td className={t.pnl < 0 ? 'loss' : 'gain'}>{rupees(t.pnl)}</td></tr>)}</tbody>
      </table></div>
    </> : days.length > 0 && <p className="note">Tap a coloured day to see what was sold.</p>}
  </section>;
}
