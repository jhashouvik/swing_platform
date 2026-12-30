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

export function useIntelligence(api) {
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
  return data;
}

export function DailyBriefing({ api }) {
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
      <span className="briefing-action">{expanded ? 'Close briefing' : 'Read briefing'}</span>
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

export default function Intelligence({ data, leftOut }) {
  const [expanded, setExpanded] = useState(false);
  if (!data && !leftOut?.length) return null;
  const mood = data?.global?.mood || 'unavailable';
  const newsLabel = data?.news?.label || 'Unavailable';
  const moodDescriptions = {
    supportive: 'Global market conditions are broadly favourable for Indian equities.',
    mixed: 'Global market signals are showing mixed trends.',
    weak: 'Global market conditions indicate potential pressure on Indian equities.',
    unavailable: 'Global market information is currently unavailable.',
  };
  const newsTone = (() => {
    const value = newsLabel.toLowerCase();
    if (value.includes('positive') || value.includes('bullish')) return 'positive';
    if (value.includes('negative') || value.includes('bearish')) return 'negative';
    if (value.includes('neutral') || value.includes('mixed')) return 'neutral';
    return 'unavailable';
  })();
  const headlines = data?.headlines || [];

  return <section className="global-cues-card">
    <div className="global-cues-header">
      <div className="global-cues-heading">
        <div className="global-cues-icon" aria-hidden="true">◎</div>
        <div>
          <h3>GLOBAL MARKET CUES</h3>
          <p>Global signals influencing Indian equities</p>
        </div>
      </div>
      <span className={`global-mood-badge ${mood}`}>
        <span className="status-dot" />
        {mood}
      </span>
    </div>

    {data && <div className="global-cues-grid">
      <div className={`cue-panel market-mood ${mood}`}>
        <div className="cue-panel-label"><span>◈</span> MARKET MOOD</div>
        <h2>{mood}</h2>
        <p>{moodDescriptions[mood] || 'Global market conditions are being assessed.'}</p>
      </div>
      <div className={`cue-panel news-sentiment ${newsTone}`}>
        <div className="cue-panel-label"><span>◉</span> NEWS SENTIMENT</div>
        <h2>{newsLabel}</h2>
        <p>{data.news?.reason || 'Based on the latest available market headlines.'}</p>
      </div>
    </div>}

    {data && <div className="global-headlines">
      <button className="global-headlines-toggle" type="button" onClick={() => setExpanded(value => !value)}
        aria-expanded={expanded}>
        <div className="headlines-heading">
          <span className="headlines-icon" aria-hidden="true">▤</span>
          <div>
            <strong>LATEST MARKET HEADLINES</strong>
            <small>Recent developments impacting global markets</small>
          </div>
        </div>
        <div className="headlines-action">
          <span className="headline-count">{headlines.length} Articles</span>
          <span className={`headline-chevron ${expanded ? 'open' : ''}`} aria-hidden="true">↓</span>
        </div>
      </button>
      {expanded && <div className="global-headlines-list">
        {headlines.length > 0 ? headlines.map((item, index) => <article className="global-headline-item" key={item.link || index}>
          <div className="headline-number">{String(index + 1).padStart(2, '0')}</div>
          <div className="headline-content">
            <span className="headline-category">{item.category || 'MARKET NEWS'}</span>
            <a href={item.link} target="_blank" rel="noopener noreferrer">
              {item.title}<span className="external-icon" aria-hidden="true"> ↗</span>
            </a>
            <small>{item.published ? day(item.published) : ''}</small>
          </div>
        </article>) : <p className="headlines-empty">No market headlines available currently.</p>}
      </div>}
    </div>}

    {leftOut?.length > 0 && <div className="global-cues-note">
      <strong>Left out of today's picks:</strong>{' '}
      {leftOut.map(x => `${x.symbol} (${x.reason})`).join(' · ')}
    </div>}
  </section>;
}
