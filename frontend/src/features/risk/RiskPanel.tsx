import { countdown, num, usd } from '../../lib/format';
import type { AccountStatus, Position, RiskSnapshot } from '../../types/api';

interface Props {
  risk: RiskSnapshot | null;
  positions: Position[];
  lastPrices: Record<string, number>;
  now: number;
}

export function StatusPill({ status }: { status: AccountStatus }) {
  return <span className={`pill ${status === 'ACTIVE' ? 'ok' : 'bad'}`}>{status}</span>;
}

/**
 * Each bar: red = loss already taken (realized today + open loss), amber = risk still
 * reserved down to the stops, grey = room left. Red + amber only changes when a fill
 * happens: as price falls toward a stop, red grows into amber.
 */
export function RiskPanel({ risk, positions, lastPrices, now }: Props) {
  if (!risk) {
    return (
      <section className="panel risk">
        <div className="panel-head">
          <b>Risk rules</b>
        </div>
        <p className="muted small">Loading…</p>
      </section>
    );
  }

  let openLoss = 0;
  let floating = 0;
  for (const p of positions) {
    const last = lastPrices[p.symbol];
    if (last === undefined) continue;
    const pnl = (p.side === 'LONG' ? last - num(p.entry_price) : num(p.entry_price) - last) * num(p.qty);
    floating += pnl;
    openLoss += Math.min(num(p.risk), Math.max(0, -pnl));
  }
  const reserved = Math.max(0, num(risk.committed_risk) - openLoss);

  const realized = num(risk.realized_today);
  const dailyBudget = num(risk.daily_loss_limit) + Math.max(0, realized); // profit today adds room
  const dailyUsed = Math.max(0, -realized) + openLoss;

  const ddLimit = num(risk.max_drawdown_limit);
  const ddUsed = Math.max(0, num(risk.peak_balance) - num(risk.balance)) + openLoss;

  return (
    <section className="panel risk">
      <div className="panel-head">
        <b>Risk rules</b>
        <StatusPill status={risk.status} />
      </div>
      <Meter title="Daily loss limit" usedLabel="Loss today" used={dailyUsed} reserved={reserved} limit={dailyBudget} />
      <Meter title="Max drawdown (from peak)" usedLabel="Drawdown" used={ddUsed} reserved={reserved} limit={ddLimit} />
      <div className="stats">
        <Stat label="Equity" value={usd(num(risk.balance) + floating)} />
        <Stat label="Start of day" value={usd(num(risk.start_of_day_balance))} />
        <Stat label="Peak balance" value={usd(num(risk.peak_balance))} />
      </div>
      <div className="muted small">
        Daily reset in {countdown(Date.parse(risk.next_reset) - now)} · {risk.next_reset.slice(11, 16)} UTC
      </div>
    </section>
  );
}

interface MeterProps {
  title: string;
  usedLabel: string;
  used: number;
  reserved: number;
  limit: number;
}

function Meter({ title, usedLabel, used, reserved, limit }: MeterProps) {
  const room = limit - used - reserved;
  const scale = limit * 1.1; // the bar runs to 110% so a breach is visible
  const width = (v: number) => `${Math.min(100, Math.max(0, (v / scale) * 100))}%`;
  const pct = limit > 0 ? Math.round(((used + reserved) / limit) * 100) : 0;
  return (
    <div className="meter">
      <div className="meter-head">
        <span>{title}</span>
        <span className={used > limit ? 'down' : 'muted'}>
          {pct}% of {usd(limit)}
        </span>
      </div>
      <div className="legend">
        <span>
          <i className="sw red" />
          {usedLabel} <b>{usd(used)}</b>
        </span>
        <span>
          <i className="sw amber" />
          Reserved <b>{usd(reserved)}</b>
        </span>
        <span>
          <i className="sw gray" />
          {room >= 0 ? 'Room' : 'Over'} <b className={room < 0 ? 'down' : ''}>{usd(Math.abs(room))}</b>
        </span>
      </div>
      <div className="bar">
        <div className="bar-over" />
        <div className="bar-used" style={{ width: width(used) }} />
        <div className="bar-reserved" style={{ left: width(used), width: width(reserved) }} />
        <div className="bar-limit" />
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <span>{label}</span>
      <b>{value}</b>
    </div>
  );
}
