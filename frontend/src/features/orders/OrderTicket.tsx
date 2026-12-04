import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import { useToasts } from '../../components/Toasts';
import { num, price as fmtPrice, usd } from '../../lib/format';
import { ApiError, api, newClientOrderId } from '../../lib/http';
import type { OrderResult, RiskSnapshot, Side } from '../../types/api';

interface Props {
  accountId: number;
  symbol: string;
  lastPrice: number | null;
  risk: RiskSnapshot | null;
  onPreviewStop: (stop: number | null) => void;
  onPlaced: () => void;
}

export function OrderTicket({ accountId, symbol, lastPrice, risk, onPreviewStop, onPlaced }: Props) {
  const toasts = useToasts();
  const [side, setSide] = useState<Side>('BUY');
  const [qty, setQty] = useState('0.01');
  const [stop, setStop] = useState('');
  const [busy, setBusy] = useState(false);

  const qtyN = Number(qty);
  const stopN = Number(stop);
  const base = symbol.replace(/USDT$/, '');
  const ready = qtyN > 0 && stopN > 0 && lastPrice !== null;
  const wrongSide = ready && (side === 'BUY' ? stopN >= lastPrice : stopN <= lastPrice);
  const orderRisk = ready && !wrongSide ? qtyN * Math.abs(lastPrice - stopN) : null;
  const room = risk ? Math.min(num(risk.daily_room), num(risk.drawdown_room)) : null;
  const over = orderRisk !== null && room !== null && orderRisk > room;
  const locked = risk !== null && risk.status !== 'ACTIVE';

  useEffect(() => {
    onPreviewStop(stopN > 0 && !locked ? stopN : null);
  }, [stopN, locked, onPreviewStop]);
  useEffect(() => () => onPreviewStop(null), [onPreviewStop]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ready || wrongSide || locked || busy) return;
    setBusy(true);
    try {
      // The button stays enabled when the order is over the room: the server is the
      // judge, and it rejects atomically (that is the point of the risk engine).
      const res = await api<OrderResult>(`/accounts/${accountId}/orders`, {
        method: 'POST',
        body: { symbol, side, qty, stop_price: stop, client_order_id: newClientOrderId() },
      });
      const fillPrice = res.fill ? fmtPrice(num(res.fill.price)) : '—';
      toasts.push('ok', 'Order filled', `${side} ${qty} ${base} @ ${fillPrice} · ${usd(num(res.position?.risk))} risk reserved`);
      setStop('');
      onPlaced();
    } catch (err) {
      if (err instanceof ApiError) {
        toasts.push('err', err.code === 'RISK_REJECTED' ? 'Blocked by risk engine' : 'Order not placed', err.message);
      } else {
        toasts.push('err', 'Order not placed', 'Could not reach the server');
      }
    } finally {
      setBusy(false);
    }
  }

  let hint = '';
  if (wrongSide) hint = side === 'BUY' ? 'A long needs its stop below the price' : 'A short needs its stop above the price';
  else if (over && orderRisk !== null && room !== null) hint = `Over by ${usd(orderRisk - room)} · the server will reject this`;

  return (
    <form className="panel ticket" onSubmit={submit}>
      <div className="panel-head">
        <b>New order</b>
        <span className="muted small">Market · {symbol}</span>
      </div>
      <div className="side-toggle">
        <button type="button" className={side === 'BUY' ? 'buy on' : 'buy'} onClick={() => setSide('BUY')}>
          BUY
        </button>
        <button type="button" className={side === 'SELL' ? 'sell on' : 'sell'} onClick={() => setSide('SELL')}>
          SELL
        </button>
      </div>
      <label className="field-label">
        Quantity
        <div className="field">
          <input inputMode="decimal" value={qty} onChange={(e: ChangeEvent<HTMLInputElement>) => setQty(e.target.value)} />
          <span className="unit">{base}</span>
        </div>
      </label>
      <label className="field-label">
        Stop-loss price (required)
        <div className="field">
          <input
            inputMode="decimal"
            placeholder={lastPrice !== null ? fmtPrice(lastPrice * (side === 'BUY' ? 0.995 : 1.005)) : ''}
            value={stop}
            onChange={(e: ChangeEvent<HTMLInputElement>) => setStop(e.target.value.replace(/,/g, ''))}
          />
          <span className="unit">USDT</span>
        </div>
      </label>
      <div className="info">
        <span>Est. fill price</span>
        <b>{lastPrice !== null ? fmtPrice(lastPrice) : '—'}</b>
      </div>
      <div className="info">
        <span>Risk if stopped</span>
        <b className="amber">{orderRisk !== null ? usd(orderRisk) : '—'}</b>
      </div>
      <div className="info">
        <span>Room left now</span>
        <b className={room !== null && room <= 0 ? 'down' : ''}>{room !== null ? usd(Math.max(0, room)) : '—'}</b>
      </div>
      <div className="hint">{hint}</div>
      <button className={side === 'BUY' ? 'btn-buy' : 'btn-sell'} type="submit" disabled={!ready || wrongSide || busy || locked}>
        {busy ? 'Placing…' : `${side === 'BUY' ? 'Buy' : 'Sell'} ${qty || '0'} ${base}`}
      </button>
      {locked ? (
        <div className="lock-overlay">
          <b>Trading locked</b>
          <span>{risk?.status === 'FAILED' ? 'Max drawdown hit: this challenge has failed' : 'Opens again after the daily reset'}</span>
        </div>
      ) : null}
    </form>
  );
}
