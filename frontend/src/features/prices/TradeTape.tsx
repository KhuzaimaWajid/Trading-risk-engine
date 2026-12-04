import { price as fmtPrice, qty, utcTime } from '../../lib/format';
import type { TickPoint } from './usePriceStream';

export function TradeTape({ ticks }: { ticks: TickPoint[] }) {
  const rows = ticks.slice(-14).reverse();
  return (
    <div className="tape">
      <div className="tape-title">Trades</div>
      <div className="tape-row tape-head">
        <span>Price</span>
        <span>Qty</span>
        <span>Time (UTC)</span>
      </div>
      {rows.map((t) => (
        <div key={t.id} className="tape-row">
          {/* buyer was the maker -> the seller crossed the spread -> a "sell" print */}
          <span className={t.m ? 'down' : 'up'}>{fmtPrice(t.p)}</span>
          <span>{qty(t.q)}</span>
          <span className="muted">{utcTime(t.t)}</span>
        </div>
      ))}
    </div>
  );
}
