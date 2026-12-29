import React, { useEffect, useMemo, useState } from 'react';
import { RefreshCw, Search, SlidersHorizontal, ArrowUpDown, Sun, Activity, ShieldCheck, TrendingUp, Award, FlaskConical } from 'lucide-react';
import RecommendationCard from './components/RecommendationCard';
const API = import.meta.env.VITE_API_URL || 'http://localhost:8001';
const formatWhole = value => {
  if (value == null) return '—';
  const rounded = Math.round(Number(value));
  return (rounded === 0 ? 0 : rounded).toLocaleString('en-IN');
};
const formatNetReturn = value => value == null ? '—' : Number(value).toFixed(2);

const statusLabel = t => ({
  awaiting_entry: 'Waiting for next open', entry_missed: 'Not bought: opened outside range',
  open: `Holding · day ${t.days_held} of ${t.hold_days}`, exit_due: 'Sell at next open',
  target: 'Target hit', stop_loss: 'Stop loss hit', signal_exit: 'Sold on bounce', time_exit: 'Sold: time limit',
}[t.status] || t.status);
const isLive = t => ['awaiting_entry', 'open', 'exit_due'].includes(t.status);
const formatDay = value => value ? new Date(`${value}T00:00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' }) : '—';
const price = value => value == null ? '—' : `₹${formatWhole(value)}`;

function RecentDays({ days }) {
  if (!days) return <p className="note">Run the backtest again to see recent and open trades.</p>;
  return days.map(day => {
    const live = day.picks.filter(isLive).length;
    return <div className="date-result" key={day.signal_date}>
      <h4>Picked on {formatDay(day.signal_date)}{day.picks.length > 0 && ` · ${live} open · ${day.picks.length - live} closed`}</h4>
      {day.picks.length === 0 ? <p className="note">No stock qualified on this day.</p> :
      <div className="table-wrap"><table>
        <thead><tr><th>Symbol</th><th>Status</th><th>Buy price</th><th>Target</th><th>Stop</th><th>Sell / last price</th><th>Net return</th></tr></thead>
        <tbody>{day.picks.map(t => <tr key={t.symbol}>
          <td>{t.symbol}</td>
          <td><span className={`badge ${isLive(t) ? 'live' : t.status}`}>{statusLabel(t)}</span></td>
          <td>{t.entry != null ? price(t.entry) : `${price(t.entry_low)} – ${price(t.entry_high)}`}</td>
          <td>{price(t.target)}</td><td>{price(t.stop)}</td><td>{price(t.exit)}</td>
          <td className={t.pnl_pct == null ? '' : t.pnl_pct < 0 ? 'loss' : 'gain'}>{t.pnl_pct == null ? '—' : `${formatNetReturn(t.pnl_pct)}%${isLive(t) ? ' so far' : ''}`}</td>
        </tr>)}</tbody>
      </table></div>}
    </div>;
  });
}

export default function App() {
  const [data,setData]=useState(null),[loading,setLoading]=useState(false),[error,setError]=useState(''),[query,setQuery]=useState('');
  const [sortHigh,setSortHigh]=useState(true),[advanced,setAdvanced]=useState(false),[task,setTask]=useState(null),[backtest,setBacktest]=useState(null),[tab,setTab]=useState('recommendations');
  async function load(){
    try{
      const [latest,status,bt]=await Promise.all([fetch(`${API}/api/recommendations/latest`),fetch(`${API}/api/tasks/status`),fetch(`${API}/api/backtest/latest`)]);
      if(latest.ok)setData(await latest.json()); if(status.ok){const s=await status.json();setTask(s);setLoading(Boolean(s.running));} if(bt.ok){const b=await bt.json();if(b.available!==false)setBacktest(b);}
    }catch(e){setError(e.message);}
  }
  async function startTask(path){
    setError('');setLoading(true);
    try{const response=await fetch(`${API}${path}`,{method:'POST'});const payload=await response.json();if(!response.ok)throw new Error(payload.detail||'Could not start task');setTask(payload);}
    catch(e){setError(e.message);setLoading(false);}
  }
  useEffect(()=>{load();},[]);
  useEffect(()=>{
    if(!task?.running)return;
    const timer=setInterval(async()=>{try{const response=await fetch(`${API}/api/tasks/status`);const status=await response.json();setTask(status);setLoading(Boolean(status.running));
      if(!status.running){if(status.status==='failed')setError(status.error||'Task failed');
        if(status.task==='scan'&&status.status==='completed'){const latest=await fetch(`${API}/api/recommendations/latest`);if(latest.ok)setData(await latest.json());}
        if(status.task==='backtest'&&status.status==='completed'){setBacktest(status.result);setTab('backtest');}}
    }catch(e){setError(e.message);}},2000);return()=>clearInterval(timer);
  },[task?.running,task?.task]);
  const recommendations=data?.recommendations||[],best=[...recommendations].sort((a,b)=>b.score-a.score)[0];
  const visible=useMemo(()=>recommendations.filter(x=>x.symbol?.toLowerCase().includes(query.toLowerCase())).sort((a,b)=>sortHigh?b.score-a.score:a.score-b.score),[recommendations,query,sortHigh]);
  const sentiment=data?.market_sentiment;
  return <main className="page"><header className="nav"><div className="brand"><span className="brand-mark">◆</span> N S E <b>500</b></div><div className="nav-right"><span>Dashboard</span><span className="nav-icon"><Sun size={18}/></span><span className="avatar">SW</span></div></header>
    <section className="content"><div className="hero"><div><div className="eyebrow">INDIA EQUITIES · SWING RESEARCH</div><h1>Daily stock intelligence</h1><p>Ranked swing-trade candidates for the next 3–4 trading sessions.</p></div><button className="run-btn" onClick={()=>startTask('/api/recommendations/run')} disabled={loading}><RefreshCw size={16}/>{loading?'Working…':'Run scan'}</button></div>
      {sentiment&&<section className="sentiment"><div><small>MARKET-AWARE ENGINE</small><b>{sentiment.regime?.replaceAll('_',' ').toUpperCase()} · {formatWhole(sentiment.score)}/100</b></div><span>Breadth {formatWhole(sentiment.breadth_pct)}%</span><span>NIFTY 20D {formatWhole(sentiment.nifty_20d_return_pct)}%</span><span>Bank 20D {formatWhole(sentiment.bank_20d_return_pct)}%</span><span>India VIX {formatWhole(sentiment.india_vix)}</span></section>}
      <section className="metrics"><div className="metric"><div><Activity size={16}/> Active signals</div><strong>{recommendations.length}</strong><small>{data?.qualified_count??0} passed filters</small></div><div className="metric"><div><ShieldCheck size={16}/> Trust winner</div><strong>{best?.symbol||'—'}</strong><small>{best? `Score ${formatWhole(best.score)}/100`:'Awaiting qualified setup'}</small></div><div className="metric"><div><TrendingUp size={16}/> Growth leader</div><strong>{best?.symbol||'—'}</strong><small>{best?(best.target?`Target ₹${formatWhole(best.target)}`:'Exit on bounce'):'No active setup'}</small></div><div className="metric"><div><Award size={16}/> Top pick</div><strong>{best?.symbol||'—'}</strong><small>{best?'Highest ranked candidate':'Awaiting scan'}</small></div></section>
      <section className="board"><div className="toolbar"><div className="tabs"><button className={tab==='recommendations'?'tab active':'tab'} onClick={()=>setTab('recommendations')}>Recommendations</button>{tab==='recommendations'&&<button className={advanced?'tab toggled':'tab'} aria-pressed={advanced} onClick={()=>setAdvanced(!advanced)}>Advanced</button>}<button className={tab==='backtest'?'tab active':'tab'} onClick={()=>setTab('backtest')}>Backtest</button></div>
        <div className="tools">{tab==='recommendations'&&<><div className="search"><Search size={16}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search stocks…"/></div><button className="icon-btn" title="Toggle advanced details" onClick={()=>setAdvanced(!advanced)}><SlidersHorizontal size={17}/></button><button className="icon-btn" title="Sort by score" onClick={()=>setSortHigh(!sortHigh)}><ArrowUpDown size={17}/></button></>}<button className="icon-btn" title="Run historical backtest" onClick={()=>{setTab('backtest');startTask('/api/backtest/run');}} disabled={loading}><FlaskConical size={17}/></button></div></div>
        {task?.running&&<div className="task-status"><b>{task.task==='backtest'?'Historical backtest':'Market scan'}:</b> {task.message} <span>{task.progress}/{task.total||'—'}</span></div>}{error&&<div className="error">{error}</div>}
        {tab==='recommendations'?<><div className="caption">NIFTY 500 · Technical + market regime scoring <span>{data?.as_of_date||'No scan yet'} · {data?.daily_locked?'Daily set locked':''}</span></div>
          {visible.length?<div className="cards">{visible.map((item,index)=><RecommendationCard key={item.symbol} item={item} rank={index+1} advanced={advanced}/>)}</div>:<div className="empty"><ShieldCheck size={29}/><h2>No qualified recommendations yet</h2><p>{data?.pipeline_message||'Run a market scan. Repeated scans on the same India date return the same saved set.'}</p><button className="secondary-btn" onClick={()=>startTask('/api/recommendations/run')} disabled={loading}><RefreshCw size={15}/> Run market scan</button></div>}</>
        :<section className="backtest-result"><div className="backtest-heading"><h2>Historical backtest · up to {backtest?.recommendations_per_date||4} picks per date</h2><button className="secondary-btn" onClick={()=>startTask('/api/backtest/run')} disabled={loading}>Run backtest</button></div>
          {backtest?<><p className="note">Strategy: <b>{backtest.strategy||'momentum'}</b> · {backtest.period} of data · after {formatWhole(backtest.round_trip_cost_bps)} bps costs{backtest.data_as_of&&<> · prices up to <b>{formatDay(backtest.data_as_of)}</b></>}</p>
            {backtest.stats_through&&<p className="note">The totals below include signals up to {formatDay(backtest.stats_through)}. Newer picks are listed further down and counted once their holding period ends.</p>}
            <div className="backtest-grid">{[['Total return','total_return_pct','%'],['Win rate','win_rate_pct','%'],['Avg per trade','average_return_pct','%'],['Profit factor','profit_factor',''],['Trades','trades','']].map(([label,key,unit])=>{const value=backtest.summary?.[key];const signed=key==='total_return_pct'||key==='average_return_pct';return <div key={key}><small>{label}</small><b className={signed&&value!=null?(value<0?'loss':'gain'):''}>{value==null?'—':`${key==='profit_factor'||key==='average_return_pct'?formatNetReturn(value):formatWhole(value)}${unit}`}</b></div>;})}</div>
            {backtest.walk_forward?.available&&<><h3>Consistency over time</h3><div className="table-wrap"><table><thead><tr><th>Period</th><th>Trades</th><th>Win rate</th><th>Avg per trade</th><th>Profit factor</th></tr></thead><tbody>{['train','validation','test'].map(split=>{const m=backtest.walk_forward[split];return <tr key={split}><td className="cap">{split}</td><td>{formatWhole(m.trades)}</td><td>{formatWhole(m.win_rate_pct)}%</td><td className={m.average_return_pct<0?'loss':'gain'}>{formatNetReturn(m.average_return_pct)}%</td><td>{formatNetReturn(m.profit_factor)}</td></tr>;})}</tbody></table></div></>}
            <p className="note">Profit factor below 1 means the strategy lost money. {backtest.mongo_status}</p>
            <h3>Last 10 trading days</h3><RecentDays days={backtest.recent_days}/></>:<div className="empty"><FlaskConical size={28}/><h2>No backtest report yet</h2><p>Run the historical simulation with portfolio limits and estimated trading costs.</p><button className="secondary-btn" onClick={()=>startTask('/api/backtest/run')} disabled={loading}>Run backtest</button></div>}</section>}
      </section><footer>Research only · Not investment advice · Hypothetical backtests use estimated costs and do not predict results.</footer>
    </section></main>;
}
