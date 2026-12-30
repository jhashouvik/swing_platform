import React from 'react';
import { Check, ChevronDown, Info, TrendingUp } from 'lucide-react';
import { cleanExplanation, keyRisk } from './explanation';

export default function RecommendationCard({ item, rank, advanced, closeDate }) {
  const whole = value => {
    if (value == null) return '—';
    const rounded = Math.round(Number(value));
    return (rounded === 0 ? 0 : rounded).toLocaleString('en-IN');
  };
  const money = value => value == null ? '—' : whole(value);
  const facts = item.technical_facts || {};
  const reasons = [
    facts.ema9_above_ema21 && 'EMA 9 above EMA 21',
    facts.macd_bullish && 'Bullish MACD confirmation',
    facts.volume_ratio >= 1.5 && 'Strong volume expansion',
    facts.close_above_ema21 && 'Price above EMA 21',
    facts.above_sma200 && 'Long-term uptrend (above 200-day average)'
  ].filter(Boolean);
  return <article className="stock-card">
    <div className="accent"/>
    <div className="stock-head">
      <div><h3>{rank}. {item.symbol}</h3><span className="company-sub">NSE listed equity · Swing setup</span></div>
      <span className="score">{Math.round(item.score)} <small>/100</small></span>
    </div>
    <div className="price-grid">
      <div><label>{closeDate ? `Close on ${closeDate}` : 'Signal close'}</label><strong>{money(item.close)}</strong></div>
      <div className="align-right"><label>Entry zone <Info size={12}/></label><strong>{money(item.entry_low)} – {money(item.entry_high)}</strong></div>
    </div>
    <ul className="reasons">{(reasons.length ? reasons : ['Passed quantitative swing filters']).map((reason, index) => <li key={index}><Check size={14}/>{reason}</li>)}</ul>
    <div className="potential"><span><TrendingUp size={15}/> Trade setup</span><b>{item.target ? `Target ${money(item.target)}` : 'Exit after close above 5-day average'}</b></div>
    <p className="explanation">{cleanExplanation(item.explanation) || 'Technical momentum and trend filters passed.'} <b>Key risk: {keyRisk(item)}.</b></p>
    {item.ai_review?.status === 'reviewed' && <p className="explanation"><b>AI check: {item.ai_review.verdict}.</b> {item.ai_review.reason}</p>}
    {item.intelligence && <div className="stock-news">
      <span className={`badge news-${item.intelligence.news.label.replaceAll(' ', '-')}`}>News: {item.intelligence.news.label}</span>
      {item.intelligence.warning && <span className="badge stop_loss">{item.intelligence.warning}</span>}
      {item.intelligence.headlines?.[0] && <a href={item.intelligence.headlines[0].link} target="_blank" rel="noreferrer">{item.intelligence.headlines[0].title}</a>}
    </div>}
    <div className="bottom-line"><span className="sector-tag">Swing · {item.holding_period || '3–4 days'}</span><span className="stop">Stop {money(item.stop_loss)}</span></div>
    {advanced && <div className="advanced">RSI {whole(item.rsi)} · Volume {whole(item.volume_ratio)}× · Quantity {whole(item.quantity)} · Allocation {money(item.estimated_allocation_inr)}</div>}
    <button className="expand" aria-label="More details"><ChevronDown size={17}/></button>
  </article>;
}
