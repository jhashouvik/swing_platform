import React, { useEffect, useState } from 'react';
import { apiFetch } from '../auth';

// Shows only when the exchange is about to close, or is closed, for a holiday.
export default function HolidayNotice({ api }) {
  const [message, setMessage] = useState(null);
  useEffect(() => {
    let timer, stopped = false;
    async function refresh() {
      try {
        const response = await apiFetch(`${api}/api/market/notice`);
        if (response.ok) { const payload = await response.json(); if (!stopped) setMessage(payload.message); }
      } catch { /* try again later */ }
      if (!stopped) timer = setTimeout(refresh, 3600000);
    }
    refresh();
    return () => { stopped = true; clearTimeout(timer); };
  }, [api]);
  return message ? <p className="holiday-notice" role="status">{message}</p> : null;
}
