import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import { DEFAULT_SYMBOL } from '../config';
import { useAuth } from '../features/auth/AuthContext';
import { useAccountData } from '../features/account/useAccountData';
import { OrderTicket } from '../features/orders/OrderTicket';
import { PositionsPanel } from '../features/positions/PositionsPanel';
import { PriceChart } from '../features/prices/PriceChart';
import { TradeTape } from '../features/prices/TradeTape';
import { usePriceStream } from '../features/prices/usePriceStream';
import { RiskPanel, StatusPill } from '../features/risk/RiskPanel';
import { num, price as fmtPrice, usd, utcTime } from '../lib/format';
import { api } from '../lib/http';
import { MarketSocket, socketUrl, type SocketStatus } from '../lib/ws';
import type { Account, SymbolInfo } from '../types/api';

export function Dashboard() {
  const { token, signOut } = useAuth();
  const socket = useMemo(() => new MarketSocket(() => socketUrl(token)), [token]);
  const [socketStatus, setSocketStatus] = useState<SocketStatus>('connecting');
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountId, setAccountId] = useState<number | null>(null);
  const [symbols, setSymbols] = useState<string[]>([DEFAULT_SYMBOL]);
  const [symbol, setSymbol] = useState(DEFAULT_SYMBOL);
  const [previewStop, setPreviewStop] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const off = socket.onStatus(setSocketStatus);
    socket.start();
    return () => {
      off();
      socket.stop();
    };
  }, [socket]);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    api<Account[]>('/accounts')
      .then((list) => {
        setAccounts(list);
        setAccountId((current) => current ?? list[0]?.id ?? null);
      })
      .catch(() => undefined);
    api<SymbolInfo[]>('/market/symbols')
      .then((list) => {
        const names = list.map((s) => s.symbol);
        if (names.length === 0) return;
        setSymbols(names);
        setSymbol((current) => (names.includes(current) ? current : (names[0] ?? current)));
      })
      .catch(() => undefined);
  }, []);

  // Subscribe to every symbol: open positions can be in any of them.
  useEffect(() => {
    for (const s of symbols) socket.subscribe(s);
  }, [socket, symbols]);

  // Latest price per symbol, published to React 4x per second.
  const latest = useRef<Record<string, number>>({});
  const [lastPrices, setLastPrices] = useState<Record<string, number>>({});
  useEffect(() => {
    const off = socket.onMessage((msg) => {
      if (msg.type === 'tick') latest.current[msg.s] = Number(msg.p);
    });
    const timer = window.setInterval(() => setLastPrices({ ...latest.current }), 250);
    return () => {
      off();
      window.clearInterval(timer);
    };
  }, [socket]);

  const stream = usePriceStream(socket, symbol);
  const { risk, positions, fills, refresh } = useAccountData(accountId, socket);
  const symbolPositions = useMemo(() => positions.filter((p) => p.symbol === symbol), [positions, symbol]);
  const account = accounts.find((a) => a.id === accountId) ?? null;
  const lastPrice = stream.last?.p ?? null;
  const prices = lastPrice !== null ? { ...lastPrices, [symbol]: lastPrice } : lastPrices;
  const locked = risk !== null && risk.status !== 'ACTIVE';

  return (
    <div className="dash">
      <header className="topbar">
        <div className="brand">
          <div className="logo">T</div>
          <div>
            <b>TRE</b>
            <span>Trading &amp; Risk Engine</span>
          </div>
        </div>
        <div className="vsep" />
        <div className="acct">
          {accounts.length > 1 ? (
            <select
              value={accountId ?? ''}
              onChange={(e: ChangeEvent<HTMLSelectElement>) => setAccountId(Number(e.target.value))}
            >
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          ) : (
            <b>{account?.name ?? 'Account'}</b>
          )}
          <span>Paper account · {account ? usd(num(account.starting_balance)) : '—'} start</span>
        </div>
        <div className="flex1" />
        <div className="seg">
          <span className="on">LIVE</span>
        </div>
        <div className={`feed feed-${socketStatus}`}>
          <i />
          {socketStatus === 'open' ? `${stream.tradesPerSec} trades/s` : socketStatus === 'connecting' ? 'connecting…' : 'reconnecting…'}
        </div>
        <div className="clock">{utcTime(now)} UTC</div>
        {risk ? <StatusPill status={risk.status} /> : null}
        <button type="button" className="btn-ghost" onClick={signOut}>
          Sign out
        </button>
      </header>

      <main className="grid">
        <section className="panel chart-panel">
          <div className="chart-head">
            <select
              className="symbol-select"
              value={symbol}
              onChange={(e: ChangeEvent<HTMLSelectElement>) => setSymbol(e.target.value)}
            >
              {symbols.map((s) => (
                <option key={s} value={s}>
                  {s.replace(/USDT$/, '/USDT')}
                </option>
              ))}
            </select>
            <div className={`big-price ${stream.direction > 0 ? 'up' : 'down'}`}>{lastPrice !== null ? fmtPrice(lastPrice) : '—'}</div>
            <div className="flex1" />
            <div className="mini-stat">
              Session high<b>{stream.high !== null ? fmtPrice(stream.high) : '—'}</b>
            </div>
            <div className="mini-stat">
              Session low<b>{stream.low !== null ? fmtPrice(stream.low) : '—'}</b>
            </div>
            <div className="mini-stat">
              Trades/s<b>{stream.tradesPerSec}</b>
            </div>
          </div>
          {locked ? (
            <div className="banner" role="alert">
              <b>Account locked by a risk rule</b>
              <span>
                {risk?.status === 'FAILED'
                  ? 'Max drawdown broken: the challenge has failed.'
                  : `Daily loss limit broken · positions closed · trading resumes after the ${risk?.next_reset.slice(11, 16)} UTC reset`}
              </span>
            </div>
          ) : null}
          <div className="chart-body">
            <PriceChart ticks={stream.ticks} version={stream.version} positions={symbolPositions} previewStop={previewStop} />
            <TradeTape ticks={stream.ticks} />
          </div>
        </section>

        {accountId !== null ? (
          <PositionsPanel accountId={accountId} positions={positions} fills={fills} lastPrices={prices} onChanged={() => void refresh()} />
        ) : (
          <section className="panel positions" />
        )}

        <div className="right-col">
          {accountId !== null ? (
            <OrderTicket
              accountId={accountId}
              symbol={symbol}
              lastPrice={lastPrice}
              risk={risk}
              onPreviewStop={setPreviewStop}
              onPlaced={() => void refresh()}
            />
          ) : null}
          <RiskPanel risk={risk} positions={positions} lastPrices={prices} now={now} />
        </div>
      </main>
    </div>
  );
}
