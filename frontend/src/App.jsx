import React, { useEffect, useMemo, useState } from 'react';
import { RefreshCw, Search, SlidersHorizontal, ArrowUpDown, Sun, Activity, ShieldCheck, TrendingUp, Award, FlaskConical } from 'lucide-react';
import RecommendationCard from './components/RecommendationCard';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8001';

export default function App() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [sortHigh, setSortHigh] = useState(true);
  const [advanced, setAdvanced] = useState(false);
  const [task, setTask] = useState(null);
  const [backtest, setBacktest] = useState(null);

  async function load() {
    try {
      const [latest, status] = await Promise.all([
        fetch(`${API}/api/recommendations/latest`),
        fetch(`${API}/api/tasks/status`)
      ]);
      if (latest.ok) setData(await latest.json());
      if (status.ok) {
        const s = await status.json();
        setTask(s);
        setLoading(Boolean(s.running));
      }
    } catch (e) { setError(e.message); }
  }

  async function startTask(path) {
    setError('');
    setLoading(true);
    try {
      const response = await fetch(`${API}${path}`, { method: 'POST' });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || 'Could not start task');
      setTask(payload);
    } catch (e) {
      setError(e.message);
      setLoading(false);
    }
  }

  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (!task?.running) return;
    const timer = setInterval(async () => {
      try {
        const response = await fetch(`${API}/api/tasks/status`);
        const status = await response.json();
        setTask(status);
        setLoading(Boolean(status.running));
        if (!status.running) {
          if (status.status === 'failed') setError(status.error || 'Task failed');
          if (status.task === 'scan' && status.status === 'completed') {
            const latest = await fetch(`${API}/api/recommendations/latest`);
            if (latest.ok) setData(await latest.json());
          }
          if (status.task === 'backtest' && status.status === 'completed') setBacktest(status.result);
        }
      } catch (e) { setError(e.message); }
    }, 2000);
    return () => clearInterval(timer);
  }, [task?.running, task?.task]);

  const recommendations = data?.recommendations || [];
  const best = [...recommendations].sort((a, b) => b.score - a.score)[0];
  const visible = useMemo(() => recommendations
    .filter(item => item.symbol?.toLowerCase().includes(query.toLowerCase()))
    .sort((a, b) => sortHigh ? b.score - a.score : a.score - b.score),
    [recommendations, query, sortHigh]);

  const noResultsMessage = recommendations.length
    ? 'No stocks match your search.'
    : data?.qualified_count > 0
      ? `${data.qualified_count} stocks passed the strategy filters, but this saved scan contains no displayed recommendations. Run the scan again after updating the backend, or inspect the API response.`
      : data?.pipeline_message || 'Run a market scan to identify candidates. The engine will not manufacture four picks if filters are not met.';

  return <main className="page">
    <header className="nav">
      <div className="brand"><span className="brand-mark">◆</span> N S E <b>500</b></div>
      <div className="nav-right"><span>Dashboard</span><span className="nav-icon"><Sun size={18}/></span><span className="avatar">SW</span></div>
    </header>
    <section className="content">
      <div className="hero">
        <div><div className="eyebrow">INDIA EQUITIES · SWING RESEARCH</div>
          <h1>Daily stock intelligence</h1><p>Ranked swing-trade candidates for the next 3–4 trading sessions.</p>
        </div>
        <button className="run-btn" onClick={() => startTask('/api/recommendations/run')} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'spin' : ''}/>{loading ? 'Working…' : 'Run scan'}
        </button>
      </div>
      <section className="metrics">
        <div className="metric"><div><Activity size={16}/> Active signals</div><strong>{recommendations.length}</strong><small>{data?.qualified_count != null ? `${data.qualified_count} passed filters` : 'Qualified candidates'}</small></div>
        <div className="metric"><div><ShieldCheck size={16}/> Trust winner</div><strong>{best?.symbol || '—'}</strong><small>{best ? `Score ${best.score}/100` : 'Awaiting qualified setup'}</small></div>
        <div className="metric"><div><TrendingUp size={16}/> Growth leader</div><strong>{best?.symbol || '—'}</strong><small>{best ? `Target ₹${Number(best.target).toLocaleString('en-IN')}` : 'No active setup'}</small></div>
        <div className="metric"><div><Award size={16}/> Top pick</div><strong>{best?.symbol || '—'}</strong><small>{best ? 'Highest ranked candidate' : 'Awaiting scan'}</small></div>
      </section>
      <section className="board">
        <div className="toolbar">
          <div className="tabs"><span className="tab active">3–4 Day Swing</span><button className={advanced ? 'tab' : 'tab active'} onClick={() => setAdvanced(false)}>Normal</button><button className={advanced ? 'tab active' : 'tab'} onClick={() => setAdvanced(true)}>Advanced</button></div>
          <div className="tools">
            <div className="search"><Search size={16}/><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search stocks…"/></div>
            <button className="icon-btn" title="Toggle advanced details" onClick={() => setAdvanced(!advanced)}><SlidersHorizontal size={17}/></button>
            <button className="icon-btn" title="Sort by score" onClick={() => setSortHigh(!sortHigh)}><ArrowUpDown size={17}/></button>
            <button className="icon-btn" title="Run historical backtest" onClick={() => startTask('/api/backtest/run')} disabled={loading}><FlaskConical size={17}/></button>
          </div>
        </div>
        {task?.running && <div className="task-status"><b>{task.task === 'backtest' ? 'Historical backtest' : 'Market scan'}:</b> {task.message} <span>{task.progress}/{task.total || '—'}</span></div>}
        {error && <div className="error">{error}</div>}
        <div className="caption">NIFTY 500 · Ranked by technical trend, momentum, MACD and volume confirmation <span>{data?.as_of_date || 'No scan yet'}</span></div>
        {visible.length ? <div className="cards">{visible.map((item, index) => <RecommendationCard key={item.symbol} item={item} rank={index + 1} advanced={advanced}/>)}</div> :
          <div className="empty"><ShieldCheck size={29}/><h2>{recommendations.length ? 'No matching stocks' : 'No qualified recommendations yet'}</h2>
            <p>{noResultsMessage}</p>
            {!recommendations.length && <button className="secondary-btn" onClick={() => startTask('/api/recommendations/run')} disabled={loading}><RefreshCw size={15}/> Run market scan</button>}
          </div>}
        {backtest && <section className="backtest-result"><h2>Historical backtest summary</h2>
          <div className="backtest-grid">{Object.entries(backtest.summary || {}).map(([key, value]) => <div key={key}><small>{key.replaceAll('_',' ')}</small><b>{value ?? '—'}</b></div>)}</div>
          <p>Historical simulation only. Costs and slippage are excluded; results do not predict future returns.</p>
        </section>}
      </section>
      <footer>Research only · Not investment advice · Backtest results are hypothetical and require independent validation.</footer>
    </section>
  </main>;
}
