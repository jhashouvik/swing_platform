import React, { useState } from 'react';

const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const parse = value => new Date(`${value}T00:00:00`);
const label = value => parse(value).toLocaleDateString('en-IN', { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' });

// A calendar in which only days a simulation can start on are clickable.
export default function DatePicker({ value, calendar, onChange }) {
  const [open, setOpen] = useState(false), [month, setMonth] = useState(null);
  if (!calendar) return <button type="button" className="date-button" disabled>Loading…</button>;
  const shown = month || parse(value || calendar.earliest);
  const year = shown.getFullYear(), m = shown.getMonth();
  const blanks = (new Date(year, m, 1).getDay() + 6) % 7;
  const count = new Date(year, m + 1, 0).getDate();
  const why = date => {
    const key = iso(date);
    if (date.getDay() === 0 || date.getDay() === 6) return 'Weekend';
    if (calendar.holidays[key]) return `Market holiday: ${calendar.holidays[key]}`;
    if (key < calendar.earliest) return 'This opening has passed';
    if (key > calendar.latest) return 'Too far ahead';
    return '';
  };
  const move = step => setMonth(new Date(year, m + step, 1));
  return <div className="date-picker">
    <button type="button" className="date-button" aria-expanded={open} onClick={() => { setMonth(null); setOpen(!open); }}>{value ? label(value) : 'Choose a day'}</button>
    {open && <div className="date-pop">
      <div className="date-head">
        <button type="button" aria-label="Previous month" disabled={iso(new Date(year, m, 1)) <= calendar.earliest} onClick={() => move(-1)}>‹</button>
        <b>{shown.toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</b>
        <button type="button" aria-label="Next month" disabled={iso(new Date(year, m + 1, 1)) > calendar.latest} onClick={() => move(1)}>›</button>
      </div>
      <div className="date-grid">
        {['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'].map(d => <small key={d}>{d}</small>)}
        {Array.from({ length: blanks }, (_, i) => <span key={`b${i}`} />)}
        {Array.from({ length: count }, (_, i) => {
          const date = new Date(year, m, i + 1), reason = why(date), key = iso(date);
          return <button type="button" key={key} data-date={key} title={reason || label(key)} disabled={Boolean(reason)}
            className={key === value ? 'picked' : ''} onClick={() => { onChange(key); setOpen(false); }}>{i + 1}</button>;
        })}
      </div>
      <p>Greyed: passed openings, weekends and market holidays.</p>
    </div>}
  </div>;
}
