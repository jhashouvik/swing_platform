import React, { useEffect, useMemo, useState } from 'react';
import { apiFetch } from './auth';
import { RefreshCw, Search, SlidersHorizontal, ArrowUpDown, Activity, ShieldCheck, TrendingUp, Award, FlaskConical, UserRound, ChevronDown, Settings, Shield, LogOut } from 'lucide-react';
import RecommendationCard from './components/RecommendationCard';
import IndexTicker from './components/IndexTicker';
import Intelligence, { DailyBriefing, useIntelligence } from './components/Intelligence';
import Simulation from './components/Simulation';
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
  price_adjusted: 'Check split / bonus', no_data: 'Price unavailable',
}[t.status] || t.status);
const isLive = t => ['awaiting_entry', 'open', 'exit_due'].includes(t.status);
const formatDay = value => value ? new Date(`${value}T00:00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' }) : '—';
const price = value => value == null ? '—' : formatWhole(value);

function RecentDays({ days }) {
  if (!days) return <p className="note">Run the backtest again to see recent and open trades.</p>;
  return days.map(day => {
    const live = day.picks.filter(isLive).length;
    return <div className="date-result" key={day.signal_date}>
      <h4><span className={`badge ${day.source === 'published' ? 'live' : ''}`}>{day.source === 'published' ? 'Shown to you' : 'Simulated'}</span> Picked on {formatDay(day.signal_date)}{day.picks.length > 0 && ` · ${live} open · ${day.picks.length - live} closed`}</h4>
      {day.picks.length === 0 ? <p className="note">No stock qualified on this day.</p> :
      <div className="table-wrap"><table>
        <thead><tr><th>Symbol</th><th>Status</th><th>Buy price</th><th>Target</th><th>Stop</th><th>Sell / last price</th><th>Net return</th></tr></thead>
        <tbody>{day.picks.map(t => <tr key={t.symbol}>
          <td>{t.symbol}</td>
          <td><span className={`badge ${isLive(t) ? 'live' : t.status}`}>{statusLabel(t)}</span></td>
          <td>{t.entry != null ? <>{price(t.entry)} <small>on {shortDay(t.entry_date)}</small></> : `${price(t.entry_low)} – ${price(t.entry_high)}`}</td>
          <td>{price(t.target)}</td><td>{price(t.stop)}</td><td>{price(t.exit)}</td>
          <td className={t.pnl_pct == null ? '' : t.pnl_pct < 0 ? 'loss' : 'gain'}>{t.pnl_pct == null ? '—' : `${formatNetReturn(t.pnl_pct)}%${isLive(t) ? ' so far' : ''}`}</td>
        </tr>)}</tbody>
      </table></div>}
    </div>;
  });
}

const trackerLabel = t => ({
  waiting: 'Waiting for next open', entry_missed: 'Not bought', open: `Holding · day ${t.days_held} of ${t.hold_days}`,
  exit_due: 'Sell at next open', target: 'Target hit', stop_loss: 'Stop loss hit', signal_exit: 'Sold on bounce',
  time_exit: 'Sold: time limit', price_adjusted: 'Check split / bonus', no_data: 'Price unavailable',
}[t.status] || t.status);
const exact = value => value == null ? '—' : Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2 });
const shortDay = value => value ? new Date(`${value}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' }) : '';
function nextStep(t) {
  if (t.status === 'waiting') return `Buy only if it opens between ${exact(t.entry_low)} and ${exact(t.entry_high)}`;
  if (t.status === 'entry_missed') return `Skip: opened outside the range on ${shortDay(t.entry_date)}`;
  if (t.status === 'exit_due') return 'Sell at the next open';
  if (t.status === 'open') {
    if (t.days_held >= t.hold_days) return 'Last day: sell before the close';
    if (t.to_stop_pct < 0.5) return 'Close to stop loss';
    if (t.to_target_pct != null && t.to_target_pct < 0.5) return 'Close to target';
    return 'Hold with target and stop in place';
  }
  if (t.exit_date) return `Closed on ${shortDay(t.exit_date)} at ${exact(t.exit)}`;
  return '—';
}

const CLOSED = ['target', 'stop_loss', 'time_exit', 'signal_exit'];
const resultDate = t => CLOSED.includes(t.status) ? t.exit_date : t.status === 'entry_missed' ? t.entry_date : null;
const netReturn = t => <td className={t.pnl_pct == null ? '' : t.pnl_pct < 0 ? 'loss' : 'gain'}>{t.pnl_pct == null ? '—' : `${formatNetReturn(t.pnl_pct)}%`}</td>;
const lastPrice = t => <td>{exact(t.last_price)}{t.price_date && <small> on {shortDay(t.price_date)}</small>}</td>;
const badge = t => <td><span className={`badge ${['waiting', 'open', 'exit_due'].includes(t.status) ? 'live' : t.status}`}>{trackerLabel(t)}</span></td>;

const BUY_COLUMNS = [['Picked', t => <td>{shortDay(t.signal_date)}</td>], ['Symbol', t => <td><b>{t.symbol}</b></td>],
  ['Buy only if it opens between', t => <td>{exact(t.entry_low)} – {exact(t.entry_high)}</td>], ['Last price', lastPrice],
  ['Target', t => <td>{exact(t.target)}</td>], ['Stop', t => <td>{exact(t.stop_loss)}</td>]];
const HOLD_COLUMNS = [['Picked', BUY_COLUMNS[0][1]], ['Symbol', BUY_COLUMNS[1][1]], ['Status', badge], ['Buy price', t => <td>{exact(t.entry)}</td>],
  ['Last price', lastPrice], ['Target', BUY_COLUMNS[4][1]], ['Stop', BUY_COLUMNS[5][1]], ['Net return so far', netReturn], ['What to do', t => <td>{nextStep(t)}</td>]];
const DONE_COLUMNS = [['Picked', BUY_COLUMNS[0][1]], ['Symbol', BUY_COLUMNS[1][1]], ['Result', badge], ['Buy price', t => <td>{exact(t.entry)}</td>],
  ['Sell price', t => <td>{exact(t.exit)}</td>], ['Date', t => <td>{shortDay(resultDate(t))}</td>], ['Net return', netReturn]];

function TrackerSection({ title, columns, rows, empty }) {
  return <>
    {title && <h3>{title}{rows.length > 0 && ` (${rows.length})`}</h3>}
    {rows.length === 0 ? <p className="note">{empty}</p> : <div className="table-wrap"><table>
      <thead><tr>{columns.map(([label]) => <th key={label}>{label}</th>)}</tr></thead>
      <tbody>{rows.map(t => <tr key={`${t.signal_date}-${t.symbol}`}>{columns.map(([label, cell]) => <React.Fragment key={label}>{cell(t)}</React.Fragment>)}</tr>)}</tbody>
    </table></div>}
  </>;
}

function Tracker({ data, error }) {
  if (!data) return <p className="note">{error || 'Checking prices for your past picks…'}</p>;
  const waiting = data.items.filter(t => t.status === 'waiting');
  const holding = data.items.filter(t => ['open', 'exit_due'].includes(t.status));
  const unchecked = data.items.filter(t => ['price_adjusted', 'no_data'].includes(t.status));
  const done = data.items.filter(resultDate).sort((a, b) => resultDate(b).localeCompare(resultDate(a)));
  const latest = done.length ? resultDate(done[0]) : null;
  const s = data.summary;
  return <section className="backtest-result">
    <p className="note">{data.market_open ? 'Market open · prices refresh about every minute' : 'Market closed · showing latest saved snapshot'} · checked {new Date(data.updated_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}. Prices can be delayed, so place the stop loss and target with your broker.</p>
    {error && <div className="error">{error}</div>}
    <TrackerSection title="Buy at the next open" columns={BUY_COLUMNS} rows={waiting} empty="No new picks waiting to be bought."/>
    <TrackerSection title="Holding now" columns={HOLD_COLUMNS} rows={holding} empty="No open trades."/>
    <TrackerSection title={latest ? `Latest results · ${shortDay(latest)}` : 'Latest results'} columns={DONE_COLUMNS}
      rows={done.filter(t => resultDate(t) === latest)} empty="No trade has closed yet."/>
    {unchecked.length > 0 && <TrackerSection title="Check these yourself" columns={HOLD_COLUMNS} rows={unchecked}/>}
    <h3>Track record</h3>
    <p className="note">Closed trades from the last 30 pick days. A handful of trades is too few to judge the win rate.</p>
    <div className="backtest-grid">{[['Closed trades', s.closed], ['Win rate', s.win_rate_pct == null ? '—' : `${s.win_rate_pct}%`], ['Average net return', s.average_return_pct == null ? '—' : `${formatNetReturn(s.average_return_pct)}%`], ['Target hit', s.target_hit], ['Stop loss hit', s.stop_hit]].map(([label, value]) => <div key={label}><small>{label}</small><b>{value ?? 0}</b></div>)}</div>
    {done.length > 0 && <details><summary>All results ({done.length})</summary><TrackerSection columns={DONE_COLUMNS} rows={done}/></details>}
  </section>;
}

function Learning({ data }) {
  if (!data) return null;
  const rows = [['Current ranking', data.current], ['Learned ranking', data.learned]].filter(([, m]) => m);
  return <>
    <h3>Self-learning</h3>
    <p className="note"><span className={`badge ${data.active ? 'target' : ''}`}>{data.active ? 'In use for new picks' : 'Not in use'}</span> {data.reason}{data.active && !data.profitable && ' It still loses money on average.'}</p>
    {rows.length > 0 && <div className="table-wrap"><table><thead><tr><th>Unseen data since {formatDay(data.holdout_from)}</th><th>Trades</th><th>Win rate</th><th>Avg per trade</th><th>Profit factor</th></tr></thead>
      <tbody>{rows.map(([label, m]) => <tr key={label}><td>{label}</td><td>{m.trades}</td><td>{m.win_rate_pct ?? '—'}%</td><td>{m.average_return_pct ?? '—'}%</td><td>{m.profit_factor ?? '—'}</td></tr>)}</tbody></table></div>}
    {data.weaknesses?.length > 0 && <p className="note">Where past trades did worst: {data.weaknesses.map(w => `${w.condition} (${w.average_return_pct}% avg)`).join(' · ')}</p>}
  </>;
}

export default function Dashboard({ user, onAccount, onAdmin, onSignOut }) {
  const intelligence = useIntelligence(API);
  const admin = user.role === 'admin';
  const [profileOpen, setProfileOpen] = useState(false);
  const [data,setData]=useState(null),[loading,setLoading]=useState(false),[error,setError]=useState(''),[query,setQuery]=useState('');
  const [sortHigh,setSortHigh]=useState(true),[advanced,setAdvanced]=useState(false),[task,setTask]=useState(null),[backtest,setBacktest]=useState(null),[tab,setTab]=useState('recommendations');
  async function load(){
    try{
      const [latest,status,bt]=await Promise.all([apiFetch(`${API}/api/recommendations/latest`),apiFetch(`${API}/api/tasks/status`),apiFetch(`${API}/api/backtest/latest`)]);
      if(latest.ok)setData(await latest.json()); if(status.ok){const s=await status.json();setTask(s);setLoading(Boolean(s.running));} if(bt.ok){const b=await bt.json();if(b.available!==false)setBacktest(b);}
    }catch(e){setError(e.message);}
  }
  async function startTask(path){
    setError('');setLoading(true);
    try{const response=await apiFetch(`${API}${path}`,{method:'POST'});const payload=await response.json();if(!response.ok)throw new Error(payload.detail||'Could not start task');setTask(payload);}
    catch(e){setError(e.message);setLoading(false);}
  }
  useEffect(()=>{load();},[]);
  // Refresh picks and the recent-trades list every minute without reloading the page.
  useEffect(()=>{
    const timer=setInterval(async()=>{
      try{
        const latest=await apiFetch(`${API}/api/recommendations/latest`);if(latest.ok)setData(await latest.json());
        if(tab==='backtest'){const bt=await apiFetch(`${API}/api/backtest/latest`);if(bt.ok){const b=await bt.json();if(b.available!==false)setBacktest(b);}}
      }catch{/* keep what is on screen and try again */}
    },60000);
    return()=>clearInterval(timer);
  },[tab]);
  const [tracker,setTracker]=useState(null),[trackerError,setTrackerError]=useState('');
  useEffect(()=>{
    if(tab!=='tracker')return;
    let timer,stopped=false;
    async function refresh(){
      let live=true;
      try{const response=await apiFetch(`${API}/api/tracker`);if(!response.ok)throw new Error('Could not load the tracker. Check the backend logs.');
        const payload=await response.json();live=Boolean(payload.live);if(!stopped){setTracker(payload);setTrackerError('');}}
      catch(e){if(!stopped)setTrackerError(e.message);}
      // keep checking slowly after hours, so it picks up the next session by itself
      if(!stopped)timer=setTimeout(refresh,live?60000:300000);
    }
    refresh();
    return()=>{stopped=true;clearTimeout(timer);};
  },[tab,data?.signal_date]);
  useEffect(()=>{
    if(!task?.running)return;
    const timer=setInterval(async()=>{try{const response=await apiFetch(`${API}/api/tasks/status`);const status=await response.json();setTask(status);setLoading(Boolean(status.running));
      if(!status.running){if(status.status==='failed')setError(status.error||'Task failed');
        if(status.task==='scan'&&status.status==='completed'){const latest=await apiFetch(`${API}/api/recommendations/latest`);if(latest.ok)setData(await latest.json());}
        if(status.task==='backtest'&&status.status==='completed'){const latest=await apiFetch(`${API}/api/backtest/latest`);setBacktest(latest.ok?await latest.json():status.result);setTab('backtest');}}
    }catch(e){setError(e.message);}},2000);return()=>clearInterval(timer);
  },[task?.running,task?.task]);
  const recommendations=data?.recommendations||[],best=[...recommendations].sort((a,b)=>b.score-a.score)[0];
  const visible=useMemo(()=>recommendations.filter(x=>x.symbol?.toLowerCase().includes(query.toLowerCase())).sort((a,b)=>sortHigh?b.score-a.score:a.score-b.score),[recommendations,query,sortHigh]);
  const sentiment=data?.market_sentiment;
  return <main className="page"><header className="nav"><div className="brand"><span className="brand-mark">◆</span> N S E <b>500</b></div><div className="nav-right profile-area"><button className={`profile-trigger ${profileOpen ? "is-open" : ""}`} type="button" aria-label="Open account menu" aria-expanded={profileOpen} onClick={() => setProfileOpen(open => !open)}><span className="profile-avatar"><UserRound size={19}/></span><span className="profile-trigger-label">My account</span><ChevronDown size={15}/></button>{profileOpen&&<><button className="profile-dismiss" aria-label="Close account menu" onClick={()=>setProfileOpen(false)}/><div className="profile-menu"><div className="profile-summary"><span className="profile-avatar large"><UserRound size={21}/></span><div><b>{user.username}</b><small>{admin ? "Administrator" : "Standard user"}</small></div></div><div className="profile-divider"/><button className="profile-menu-item" onClick={()=>{setProfileOpen(false);onAccount();}}><Settings size={16}/>Account settings</button>{admin&&<button className="profile-menu-item" onClick={()=>{setProfileOpen(false);onAdmin();}}><Shield size={16}/>Admin console<span className="admin-pill">ADMIN</span></button>}<div className="profile-divider"/><button className="profile-menu-item signout-item" onClick={()=>{setProfileOpen(false);onSignOut();}}><LogOut size={16}/>Sign out</button></div></>}</div></header>
    <IndexTicker api={API} globalFactors={intelligence?.global?.factors}/>
    <section className="content">
      <div className="hero"><div><div className="eyebrow">INDIA EQUITIES · SWING RESEARCH</div><h1>Daily stock intelligence</h1><p>Ranked swing-trade candidates for the next 3–4 trading sessions.</p></div>{admin&&<button className="run-btn" onClick={()=>startTask('/api/recommendations/run')} disabled={loading}><RefreshCw size={16}/>{loading?'Working…':'Run scan'}</button>}</div>
      <DailyBriefing api={API}/>
      <Intelligence data={intelligence} leftOut={data?.left_out}/>
      {sentiment&&<section className="sentiment"><div><small>MARKET-AWARE ENGINE</small><b>{sentiment.regime?.replaceAll('_',' ').toUpperCase()} · {formatWhole(sentiment.score)}/100</b></div><span>Breadth {formatWhole(sentiment.breadth_pct)}%</span><span>NIFTY 20D {formatWhole(sentiment.nifty_20d_return_pct)}%</span><span>Bank 20D {formatWhole(sentiment.bank_20d_return_pct)}%</span><span>India VIX {formatWhole(sentiment.india_vix)}</span></section>}
      <section className="metrics"><div className="metric"><div><Activity size={16}/> Active signals</div><strong>{recommendations.length}</strong><small>{data?.qualified_count??0} passed filters</small></div><div className="metric"><div><ShieldCheck size={16}/> Trust winner</div><strong>{best?.symbol||'—'}</strong><small>{best? `Score ${formatWhole(best.score)}/100`:'Awaiting qualified setup'}</small></div><div className="metric"><div><TrendingUp size={16}/> Growth leader</div><strong>{best?.symbol||'—'}</strong><small>{best?(best.target?`Target ${formatWhole(best.target)}`:'Exit on bounce'):'No active setup'}</small></div><div className="metric"><div><Award size={16}/> Top pick</div><strong>{best?.symbol||'—'}</strong><small>{best?'Highest ranked candidate':'Awaiting scan'}</small></div></section>
      <section className="board"><div className="toolbar"><div className="tabs"><button className={tab==='recommendations'?'tab active':'tab'} onClick={()=>setTab('recommendations')}>Recommendations</button>{tab==='recommendations'&&<button className={advanced?'tab toggled':'tab'} aria-pressed={advanced} onClick={()=>setAdvanced(!advanced)}>Advanced</button>}<button className={tab==='tracker'?'tab active':'tab'} onClick={()=>setTab('tracker')}>Tracker</button><button className={tab==='backtest'?'tab active':'tab'} onClick={()=>setTab('backtest')}>Backtest</button><button className={tab==='simulation'?'tab active':'tab'} onClick={()=>setTab('simulation')}>Simulation</button></div>
        <div className="tools">{tab==='recommendations'&&<><div className="search"><Search size={16}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search stocks…"/></div><button className="icon-btn" title="Toggle advanced details" onClick={()=>setAdvanced(!advanced)}><SlidersHorizontal size={17}/></button><button className="icon-btn" title="Sort by score" onClick={()=>setSortHigh(!sortHigh)}><ArrowUpDown size={17}/></button></>}{admin&&tab==='backtest'&&<button className="secondary-btn" onClick={()=>startTask('/api/backtest/run')} disabled={loading}>Run backtest</button>}</div></div>
        {task?.running&&task.task!=='simulation'&&<div className="task-status"><b>{task.task==='backtest'?'Historical backtest':'Market scan'}:</b> {task.message} <span>{task.progress}/{task.total||'—'}</span></div>}{error&&<div className="error">{error}</div>}
        {tab==='recommendations'?<><div className="caption">NIFTY 500 · Technical + market regime scoring <span>{data?.signal_date?`Based on the ${formatDay(data.signal_date)} close · buy in the next session${data.learned_ranking?' · ranked by learned model':''}`:'No scan yet'}</span></div>
          {visible.length?<div className="cards">{visible.map((item,index)=><RecommendationCard key={item.symbol} item={item} rank={index+1} advanced={advanced} closeDate={shortDay(data?.signal_date)}/>)}</div>:<div className="empty"><ShieldCheck size={29}/><h2>No qualified recommendations yet</h2><p>{data?.pipeline_message||'Run a market scan. A new set is published once after each market close.'}</p>{admin&&<button className="secondary-btn" onClick={()=>startTask('/api/recommendations/run')} disabled={loading}><RefreshCw size={15}/> Run market scan</button>}</div>}</>
        :tab==='tracker'?<Tracker data={tracker} error={trackerError}/>:tab==='simulation'?<Simulation api={API}/>:<section className="backtest-result"><div className="backtest-heading"><h2>Historical backtest · up to {backtest?.recommendations_per_date||4} picks per date</h2></div>
          {backtest?<><p className="note">Strategy: <b>{backtest.strategy||'momentum'}</b> · {backtest.period} of data · after {formatWhole(backtest.round_trip_cost_bps)} bps costs{backtest.data_as_of&&<> · prices up to <b>{formatDay(backtest.data_as_of)}</b></>}</p>
            {backtest.stats_through&&<p className="note">The totals below include signals up to {formatDay(backtest.stats_through)}. Newer picks are listed further down and counted once their holding period ends.</p>}
            <div className="backtest-grid">{[['Total return','total_return_pct','%'],['Win rate','win_rate_pct','%'],['Avg per trade','average_return_pct','%'],['Profit factor','profit_factor',''],['Trades','trades','']].map(([label,key,unit])=>{const value=backtest.summary?.[key];const signed=key==='total_return_pct'||key==='average_return_pct';return <div key={key}><small>{label}</small><b className={signed&&value!=null?(value<0?'loss':'gain'):''}>{value==null?'—':`${key==='profit_factor'||key==='average_return_pct'?formatNetReturn(value):formatWhole(value)}${unit}`}</b></div>;})}</div>
            {backtest.walk_forward?.available&&<><h3>Consistency over time</h3><div className="table-wrap"><table><thead><tr><th>Period</th><th>Trades</th><th>Win rate</th><th>Avg per trade</th><th>Profit factor</th></tr></thead><tbody>{['train','validation','test'].map(split=>{const m=backtest.walk_forward[split];return <tr key={split}><td className="cap">{split}</td><td>{formatWhole(m.trades)}</td><td>{formatWhole(m.win_rate_pct)}%</td><td className={m.average_return_pct<0?'loss':'gain'}>{formatNetReturn(m.average_return_pct)}%</td><td>{formatNetReturn(m.profit_factor)}</td></tr>;})}</tbody></table></div></>}
            <p className={`note ${backtest.summary?.profit_factor != null && backtest.summary.profit_factor < 1 ? 'loss' : ''}`}>Profit factor below 1 means the strategy lost money. {backtest.mongo_status}</p>
            <Learning data={backtest.learning}/><h3>Last 10 trading days</h3><p className="note"><b>Shown to you</b>: the picks published that day, with the target and stop on their cards. <b>Simulated</b>: no set was saved, so the backtest rebuilt it. The totals above are always simulated.</p><RecentDays days={backtest.recent_days}/></>:<div className="empty"><FlaskConical size={28}/><h2>No backtest report yet</h2><p>Run the historical simulation with portfolio limits and estimated trading costs.</p></div>}</section>}
      </section><footer>Research only · Not investment advice · Hypothetical backtests use estimated costs and do not predict results.</footer>
    </section></main>;
}
