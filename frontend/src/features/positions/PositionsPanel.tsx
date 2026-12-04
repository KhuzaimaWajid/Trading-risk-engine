import { useState } from 'react';
import { useToasts } from '../../components/Toasts';
import { num, price as fmtPrice, usd, utcTime } from '../../lib/format';
import { ApiError, api, newClientOrderId } from '../../lib/http';
import type { Fill, OrderResult, Position } from '../../types/api';

interface Props {
  accountId: number;
  positions: Position[];
  fills: Fill[];
  lastPrices: Record<string, number>;
  onChanged: () => void;
}

function unrealized(p: Position, last: number | undefined): number | null {
  if (last === undefined) return null;
  const diff = p.side === 'LONG' ? last - num(p.entry_price) : num(p.entry_price) - last;
  return diff * num(p.qty);
}

export function PositionsPanel({ accountId, positions, fills, lastPrices, onChanged }: Props) {
  const toasts = useToasts();
  const [closing, setClosing] = useState<number | null>(null);

  async function close(position: Position) {
    setClosing(position.id);
    try {
      const res = await api<OrderResult>(`/accounts/${accountId}/positions/${position.id}/close`, {
        method: 'POST',
        body: { client_order_id: newClientOrderId() },
      });
      const pnl = num(res.fill?.realized_pnl);
      toasts.push(pnl >= 0 ? 'ok' : 'warn', 'Position closed', `${position.symbol} @ ${fmtPrice(num(res.fill?.price))} · ${usd(pnl, true)}`);
      onChanged();
    } catch (err) {
      toasts.push('err', 'Close failed', err instanceof ApiError ? err.message : 'Could not reach the server');
    } finally {
      setClosing(null);
    }
  }

  return (
    <section className="panel positions">
      <div className="tabs">
        <span className="on">Positions ({positions.length})</span>
      </div>
      <table>
        <thead>
          <tr>
            <th>Symbol</th>
            <th>Side</th>
            <th>Qty</th>
            <th>Entry</th>
            <th>Last</th>
            <th>Stop</th>
            <th className="r">Unrealized P&amp;L</th>
            <th className="r">Risk reserved</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {positions.length === 0 ? (
            <tr>
              <td colSpan={9} className="muted">
                No open positions
              </td>
            </tr>
          ) : (
            positions.map((p) => {
              const last = lastPrices[p.symbol];
              const pnl = unrealized(p, last);
              const remaining = pnl === null ? num(p.risk) : Math.max(0, num(p.risk) - Math.max(0, -pnl));
              return (
                <tr key={p.id}>
                  <td className="strong">{p.symbol}</td>
                  <td className={p.side === 'LONG' ? 'up strong' : 'down strong'}>{p.side}</td>
                  <td>{num(p.qty)}</td>
                  <td>{fmtPrice(num(p.entry_price))}</td>
                  <td>{last !== undefined ? fmtPrice(last) : '—'}</td>
                  <td className="stop">{fmtPrice(num(p.stop_price))}</td>
                  <td className={`r ${pnl !== null && pnl < 0 ? 'down' : 'up'}`}>{pnl !== null ? usd(pnl, true) : '—'}</td>
                  <td className="r amber">{usd(remaining)}</td>
                  <td className="r">
                    <button type="button" className="btn-ghost" disabled={closing === p.id} onClick={() => void close(p)}>
                      Close
                    </button>
                  </td>
                </tr>
              );
            })
          )}
        </tbody>
      </table>
      <div className="subhead">Recent fills</div>
      <table className="fills">
        <tbody>
          {fills.slice(0, 6).map((f) => {
            const pnl = num(f.realized_pnl);
            return (
              <tr key={f.id}>
                <td className="muted">{utcTime(Date.parse(f.filled_at))}</td>
                <td className={f.side === 'BUY' ? 'up strong' : 'down strong'}>{f.side}</td>
                <td>
                  {num(f.qty)} {f.symbol.replace(/USDT$/, '')}
                </td>
                <td>{fmtPrice(num(f.price))}</td>
                <td className="muted">{f.intent === 'OPEN' ? 'opened' : 'closed'}</td>
                <td className={`r ${f.intent === 'CLOSE' ? (pnl < 0 ? 'down' : 'up') : 'muted'}`}>
                  {f.intent === 'CLOSE' ? usd(pnl, true) : '—'}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
