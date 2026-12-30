// Older saved picks end with a generic "setup can fail" sentence; remove it.
const GENERIC = /[\s;,]*(?:(?:and|but|though|although|however)[\s,]+)?(?:the|this) (?:trade )?setup (?:can|may|could) (?:still )?fail\.?/gi;

export function cleanExplanation(text) {
  const cleaned = (text || '').replace(GENERIC, '').replace(/₹\s*|\bINR\s+/g, '').trim();
  return cleaned && !/[.!?]$/.test(cleaned) ? `${cleaned}.` : cleaned;
}

export function keyRisk(item) {
  if (String(item.market_regime || '').includes('bearish')) return 'Weak overall market';
  if (item.rsi >= 64) return 'Price has already run up';
  if (item.volume_ratio >= 5) return 'Unusual volume spike, check the news';
  return 'Exit if the stop is hit';
}
