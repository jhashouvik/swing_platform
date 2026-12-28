import React, { useEffect, useState } from 'react';
import { RefreshCw, TrendingUp, ShieldAlert } from 'lucide-react';
import RecommendationCard from './components/RecommendationCard';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function App() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function load() {
    setLoading(true); setError('');
    try {
      const r = await fetch(`${API}/api/recommendations/latest`);
      if (!r.ok) throw new Error(`API returned ${r.status}`);
      setData(await r.json());
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  }
  async function runScan() {
    setLoading(true); setError('');
    try {
      const r = await fetch(`${API}/api/recommendations/run`, {method:'POST'});
      if (!r.ok) throw new Error(await r.text());
      setData(await r.json());
    } catch(e) { setError(e.message); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);
  const recs = data?.recommendations || [];

  return <main className="shell">
    <header className="topbar">
      <div><div className="eyebrow">NSE 500 · SWING SCANNER</div><h1>Daily stock recommendations</h1><p>Research candidates for a 3–4 trading day holding period.</p></div>
      <button className="refresh" onClick={runScan} disabled={loading}><RefreshCw size={16}/>{loading?'Scanning…':'Run scan'}</button>
    </header>
    <section className="stats">
      <div><span>Trading capital</span><strong>₹1,00,000</strong></div>
      <div><span>Target per setup</span><strong>3%</strong></div>
      <div><span>Holding period</span><strong>3–4 days</strong></div>
      <div><span>Selected stocks</span><strong>{recs.length} / 4</strong></div>
    </section>
    {error && <div className="error">{error}</div>}
    <div className="section-title"><div><TrendingUp size={18}/><h2>Top ranked candidates</h2></div><span>{data?.as_of_date || 'No scan yet'}</span></div>
    {recs.length ? <div className="cards">{recs.map((r,i)=><RecommendationCard key={r.symbol} item={r} rank={i+1}/>)}</div> :
      <div className="empty"><ShieldAlert size={26}/><h3>No recommendations available</h3><p>Run a scan after configuring the full NIFTY 500 universe and market-data provider. The engine will not force four picks if filters are not met.</p></div>}
    <footer>Research only · Not investment advice · Prices and signals require independent verification.</footer>
  </main>;
}
