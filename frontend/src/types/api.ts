// Mirrors backend/src/tre/api/schemas. Decimals arrive as strings; convert with num().

export type Side = 'BUY' | 'SELL';
export type PositionSide = 'LONG' | 'SHORT';
export type AccountStatus = 'ACTIVE' | 'LOCKED' | 'FAILED';
export type Intent = 'OPEN' | 'CLOSE';

export interface TokenResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
}

export interface Account {
  id: number;
  name: string;
  starting_balance: string;
  daily_loss_limit_pct: string;
  max_drawdown_pct: string;
  status: AccountStatus;
  lock_reason: string | null;
  created_at: string;
}

export interface RiskSnapshot {
  account_id: number;
  status: AccountStatus;
  lock_reason: string | null;
  day: string;
  next_reset: string;
  starting_balance: string;
  balance: string;
  start_of_day_balance: string;
  peak_balance: string;
  realized_today: string;
  daily_loss_limit: string;
  max_drawdown_limit: string;
  committed_risk: string;
  daily_room: string;
  drawdown_room: string;
}

export interface Position {
  id: number;
  account_id: number;
  symbol: string;
  side: PositionSide;
  qty: string;
  entry_price: string;
  stop_price: string;
  risk: string;
  opened_at: string;
  closed_at: string | null;
  exit_price: string | null;
  realized_pnl: string | null;
  close_reason: string | null;
}

export interface Order {
  id: number;
  client_order_id: string;
  symbol: string;
  side: Side;
  intent: Intent;
  qty: string;
  stop_price: string | null;
  position_id: number | null;
  status: 'FILLED' | 'REJECTED';
  reject_reason: string | null;
  reason: string | null;
  risk: string;
  created_at: string;
}

export interface Fill {
  id: number;
  order_id: number;
  position_id: number | null;
  symbol: string;
  side: Side;
  intent: Intent;
  price: string;
  qty: string;
  realized_pnl: string;
  filled_at: string;
}

export interface OrderResult {
  order: Order;
  fill: Fill | null;
  position: Position | null;
  duplicate: boolean;
}

export interface SymbolInfo {
  symbol: string;
  price: string | null;
  ts: string | null;
}

export interface TickRow {
  symbol: string;
  trade_id: number;
  price: string;
  qty: string;
  ts: string;
  is_buyer_maker: boolean;
}

// WebSocket messages (server -> browser)
export interface TickMsg {
  type: 'tick';
  s: string;
  id: number;
  p: string;
  q: string;
  t: number;
  m: boolean;
  it: number;
}

export interface FillMsg {
  type: 'fill';
  account_id: number;
  position_id: number;
  symbol: string;
  side: Side;
  intent: Intent;
  qty: string;
  price: string;
  realized_pnl: string;
  reason: string | null;
}

export interface AccountMsg {
  type: 'account';
  account_id: number;
  status: AccountStatus;
  lock_reason: string | null;
}

export interface HelloMsg {
  type: 'hello';
  symbols: string[];
  accounts: number[];
}

export type ServerMsg = TickMsg | FillMsg | AccountMsg | HelloMsg | { type: 'pong' };

export interface ApiErrorBody {
  error?: string;
  message?: string;
  detail?: unknown;
  reason?: string;
  [key: string]: unknown;
}
