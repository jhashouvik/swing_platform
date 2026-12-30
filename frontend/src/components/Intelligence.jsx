import React, { useEffect, useState } from 'react';
import { apiFetch } from '../auth';

const inRefreshWindow = () => {
  const now = new Date();
  const weekday = now.getDay();
  if (weekday === 0 || weekday === 6) return false;
  const minutes = now.getHours() * 60 + now.getMinutes();
  return (minutes >= 540 && minutes <= 570) || (minutes >= 915 && minutes <= 945);
};

const day = value => new Date(value).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' });
const timestamp = value => value ? new Date(value).toLocaleString('en-IN', {
  day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: true,
}) : '—';

function DailyBriefing({ api }) {
  const [briefing, setBriefing] = useState(null);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    let stopped = false;
    async function load() {
      try {
        const response = await apiFetch(`${api}/api/intelligence/briefing`);
        if (response.ok) {
          const payload = await response.json();
          if (!stopped) setBriefing(payload.available === false ? null : payload);
        }
      } catch { /* Keep the dashboard usable if the briefing endpoint is unavailable. */ }
    }
    load();
    return () => { stopped = true; };
  }, [api]);

  return <section className="daily-briefing">
    <button className="briefing-toggle" type="button" aria-expanded={expanded}
      onClick={() => setExpanded(value => !value)}>
      <span className="briefing-mark" aria-hidden="true">◎</span>
      <span className="briefing-main">
        <span className="briefing-eyebrow">DAILY GLOBAL MARKET INTELLIGENCE</span>
        <strong>Your morning market briefing</strong>
        <small>{briefing ? `Updated ${timestamp(briefing.updated_at)} · ${briefing.word_count} words` : 'Daily update scheduled for 08:00 AM IST'}</small>
      </span>
      <span className="briefing-action">{expanded ? 'Close' : 'Read briefing'} <span aria-hidden="true">{expanded ? '⌃' : '⌄'}</span></span>
    </button>
    {expanded && <div className="briefing-expanded">
      {briefing ? <>
        <p className="briefing-summary">{briefing.summary}</p>
        <div className="briefing-meta">Published {timestamp(briefing.updated_at)} · {briefing.source} · {briefing.method === 'openrouter' ? 'AI-assisted summary' : 'Headline-based summary'}</div>
        <div className="briefing-topics">{['Global markets', 'Geopolitics', 'Global policy', 'India impact'].map(topic =>
          <span key={topic} className={briefing.categories?.includes(topic) ? 'topic available' : 'topic'}>{topic}</span>)}</div>
        {briefing.headlines?.length > 0 && <div className="briefing-news">
          <h4>News behind today's briefing</h4>
          {briefing.headlines.map(item => <article key={item.link}>
            <span>{item.category}</span>
            <a href={item.link} target="_blank" rel="noreferrer">{item.title}</a>
            <small>{day(item.published)}</small>
          </article>)}
        </div>}
        <p className="briefing-disclaimer">For research context only, not a buy/sell recommendation. Verify important developments with the linked original sources.</p>
      </> : <p className="briefing-summary">The first briefing will appear after the scheduled 08:00 AM IST refresh. It will summarize global market, geopolitical and policy developments relevant to Indian investors.</p>}
    </div>}
  </section>;
}

export default function Intelligence({ api, leftOut }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    let timer, stopped = false;
    async function refresh() {
      try {
        const response = await apiFetch(`${api}/api/intelligence`);
        if (response.ok) { const payload = await response.json(); if (!stopped) setData(payload); }
      } catch { /* keep the last values */ }
      if (!stopped) timer = setTimeout(refresh, inRefreshWindow() ? 900000 : 1800000);
    }
    refresh();
    return () => { stopped = true; clearTimeout(timer); };
  }, [api]);

  if (!data && !leftOut?.length) return <DailyBriefing api={api} />;
  return <section className="intel">
    <DailyBriefing api={api} />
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
