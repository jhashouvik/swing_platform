import React, { useEffect, useState } from 'react';
import { apiFetch } from '../auth';

const day = value => new Date(value).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' });

export default function Intelligence({ api, leftOut }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    let timer, stopped = false;
    async function refresh() {
      try {
        const response = await apiFetch(`${api}/api/intelligence`);
        if (response.ok) { const payload = await response.json(); if (!stopped) setData(payload); }
      } catch { /* keep the last values */ }
      if (!stopped) timer = setTimeout(refresh, 900000);
    }
    refresh();
    return () => { stopped = true; clearTimeout(timer); };
  }, [api]);

  if (!data && !leftOut?.length) return null;
  return <section className="intel">
    {data && <>
      <div className="intel-head"><small>GLOBAL CUES</small><span className={`badge mood-${data.global.mood}`}>{data.global.mood}</span>
        <small>News mood: {data.news.label}{data.news.reason && ` · ${data.news.reason}`}</small></div>
      <div className="factors">{data.global.factors.map(f => <span key={f.name}>{f.name} <b className={f.change_pct < 0 ? 'fall' : 'rise'}>{f.change_pct < 0 ? '▼' : '▲'} {Math.abs(f.change_pct).toFixed(2)}%</b></span>)}</div>
      {data.headlines.length > 0 && <details><summary>Market headlines ({data.headlines.length})</summary>
        <ul>{data.headlines.map(h => <li key={h.link}><a href={h.link} target="_blank" rel="noreferrer">{h.title}</a> <small>{day(h.published)}</small></li>)}</ul></details>}
    </>}
    {leftOut?.length > 0 && <p className="note">Left out of today's picks: {leftOut.map(x => `${x.symbol} (${x.reason})`).join(' · ')}</p>}
  </section>;
}
