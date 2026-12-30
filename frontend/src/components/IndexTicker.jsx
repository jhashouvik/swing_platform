import React, { useEffect, useState } from 'react';
import { apiFetch } from '../auth';

const inRefreshWindow = () => {
  const now = new Date();
  const weekday = now.getDay();
  if (weekday === 0 || weekday === 6) return false;
  const minutes = now.getHours() * 60 + now.getMinutes();
  return (minutes >= 540 && minutes <= 570) || (minutes >= 915 && minutes <= 945);
};

const number = value => Math.abs(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const selectedGlobalNames = ['S&P 500', 'Nasdaq', 'Hang Seng', 'USD/INR', 'Gold'];

export default function IndexTicker({ api, globalFactors }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    let timer, stopped = false;
    async function refresh() {
      try {
        const response = await apiFetch(`${api}/api/indices`);
        if (response.ok) { const payload = await response.json(); if (!stopped) setData(payload); }
      } catch { /* keep the last values and try again */ }
      if (!stopped) timer = setTimeout(refresh, inRefreshWindow() ? 60000 : 900000);
    }
    refresh();
    return () => { stopped = true; clearTimeout(timer); };
  }, [api]);

  if (!data?.items?.length) return <div className="ticker ticker-empty">Index values are not available yet.</div>;
  const time = new Date(data.updated_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
  const selectedGlobals = selectedGlobalNames
    .map(name => globalFactors?.find(factor => factor.name === name))
    .filter(Boolean);
  const items = [...data.items, ...selectedGlobals];
  const group = copy => <div className="ticker-group" aria-hidden={copy > 0}>
    {items.map(item => {
      const movement = item.change ?? item.change_pct;
      const trend = movement > 0 ? 'up' : movement < 0 ? 'down' : 'flat';
      return <span className="ticker-item" key={item.name}>
        <b>{item.name}</b><span>{number(item.value)}</span>
        <span className={trend}>{{ up: '▲', down: '▼', flat: '■' }[trend]} {item.change == null ? `${number(item.change_pct)}%` : `${number(item.change)} (${number(item.change_pct)}%)`}</span>
      </span>;
    })}
  </div>;
  // Two identical groups make the scroll loop without a gap.
  return <>
    <div className="ticker" aria-label="Market indices"><div className="ticker-track">{group(0)}{group(1)}</div></div>
    <div className="ticker-note">Index values as of {new Date(`${data.items[0].date}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })} · checked {time} · may be delayed</div>
  </>;
}
