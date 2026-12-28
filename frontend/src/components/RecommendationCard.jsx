import React from 'react';
export default function RecommendationCard({item, rank}) {
  const money = n => n == null ? '—' : '₹' + Number(n).toLocaleString('en-IN', {maximumFractionDigits:2});
  return <article className="rec-card">
    <div className="card-head"><h3>{rank}. {item.symbol}</h3><span className="score">Score {item.score}/100</span></div>
    <div className="levels">
      <div><label>Entry</label><strong>{money(item.entry_low)}–{money(item.entry_high)}</strong></div>
      <div><label className="target-label">Target</label><strong>{money(item.target)}</strong></div>
      <div><label className="stop-label">Stop loss</label><strong>{money(item.stop_loss)}</strong></div>
    </div>
    <p className="explanation">{item.explanation || 'Technical filters passed; LLM explanation not available.'}</p>
    <div className="meta">Holding period: {item.holding_period || '3–4 trading days'}</div>
    <div className="details">RSI {item.rsi ?? '—'} · Volume {item.volume_ratio ?? '—'}x · Qty {item.quantity ?? '—'} · Allocation {money(item.estimated_allocation_inr)}</div>
  </article>;
}
