import { useEffect, useRef, useState } from 'react';
import { HISTORY_SECONDS, MAX_TICKS } from '../../config';
import { api } from '../../lib/http';
import type { MarketSocket } from '../../lib/ws';
import type { TickRow } from '../../types/api';

export interface TickPoint {
  id: number;
  t: number; // exchange time, ms
  p: number;
  q: number;
  m: boolean; // buyer was the maker = the seller hit the bid
}

export interface PriceStream {
  ticks: TickPoint[];
  version: number; // changes (at most once per animation frame) when ticks change
  last: TickPoint | null;
  direction: 1 | -1;
  tradesPerSec: number;
  high: number | null;
  low: number | null;
}

/**
 * Trades for one symbol: recent history from the API, then the live stream.
 * Trades are kept in a mutable array (no copy per trade); React re-renders at most
 * once per animation frame, however fast trades arrive.
 */
export function usePriceStream(socket: MarketSocket, symbol: string): PriceStream {
  const ticksRef = useRef<TickPoint[]>([]);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let frame: number | null = null;
    let cancelled = false;
    const bump = () => {
      if (frame !== null) return;
      frame = window.requestAnimationFrame(() => {
        frame = null;
        setVersion((v) => v + 1);
      });
    };

    ticksRef.current = [];
    bump();

    api<TickRow[]>(`/market/${symbol}/ticks?seconds=${HISTORY_SECONDS}`)
      .then((rows) => {
        if (cancelled) return;
        const live = ticksRef.current;
        const firstLive = live[0]?.id ?? Number.POSITIVE_INFINITY;
        const history = rows
          .filter((r) => r.trade_id < firstLive)
          .map((r) => ({ id: r.trade_id, t: Date.parse(r.ts), p: Number(r.price), q: Number(r.qty), m: r.is_buyer_maker }));
        ticksRef.current = [...history, ...live].slice(-MAX_TICKS);
        bump();
      })
      .catch(() => {
        // history is optional; the live stream fills the chart
      });

    const off = socket.onMessage((msg) => {
      if (msg.type !== 'tick' || msg.s !== symbol) return;
      const list = ticksRef.current;
      const lastId = list[list.length - 1]?.id ?? -1;
      if (msg.id <= lastId) return; // duplicate or out of order
      list.push({ id: msg.id, t: msg.t, p: Number(msg.p), q: Number(msg.q), m: msg.m });
      if (list.length > MAX_TICKS) list.splice(0, list.length - MAX_TICKS);
      bump();
    });

    return () => {
      cancelled = true;
      off();
      if (frame !== null) window.cancelAnimationFrame(frame);
    };
  }, [socket, symbol]);

  const ticks = ticksRef.current;
  const last = ticks[ticks.length - 1] ?? null;

  let direction: 1 | -1 = 1;
  for (let i = ticks.length - 1; i > 0 && i > ticks.length - 50; i--) {
    const a = ticks[i]!.p;
    const b = ticks[i - 1]!.p;
    if (a !== b) {
      direction = a > b ? 1 : -1;
      break;
    }
  }

  let tradesPerSec = 0;
  if (last) {
    for (let i = ticks.length - 1; i >= 0 && ticks[i]!.t > last.t - 1000; i--) tradesPerSec++;
  }

  let high: number | null = null;
  let low: number | null = null;
  for (const t of ticks) {
    high = high === null ? t.p : Math.max(high, t.p);
    low = low === null ? t.p : Math.min(low, t.p);
  }

  return { ticks, version, last, direction, tradesPerSec, high, low };
}
