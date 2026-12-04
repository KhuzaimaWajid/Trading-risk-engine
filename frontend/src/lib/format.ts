const usdFormat = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const priceFormat = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** Decimal strings from the API to numbers, for display and charts only. */
export function num(value: string | number | null | undefined): number {
  if (value === null || value === undefined) return 0;
  return typeof value === 'number' ? value : Number(value);
}

export function usd(value: number, withSign = false): string {
  const text = usdFormat.format(Math.abs(value));
  if (value < 0) return `−${text}`;
  return withSign && value > 0 ? `+${text}` : text;
}

export function price(value: number): string {
  return priceFormat.format(value);
}

export function qty(value: number, digits = 5): string {
  return value.toFixed(digits);
}

const pad = (n: number): string => String(n).padStart(2, '0');

/** HH:MM:SS in UTC. */
export function utcTime(ms: number): string {
  return new Date(ms).toISOString().slice(11, 19);
}

export function countdown(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  return `${pad(Math.floor(total / 3600))}:${pad(Math.floor((total % 3600) / 60))}:${pad(total % 60)}`;
}
