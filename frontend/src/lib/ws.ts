import type { ServerMsg } from '../types/api';

export type SocketStatus = 'connecting' | 'open' | 'closed';
type Listener = (msg: ServerMsg) => void;
type StatusListener = (status: SocketStatus) => void;

/**
 * One WebSocket for the whole page, reconnecting with exponential backoff + jitter
 * (the same policy the ingestor uses toward Binance). Subscriptions are remembered and
 * sent again after every reconnect.
 */
export class MarketSocket {
  status: SocketStatus = 'closed';
  private ws: WebSocket | null = null;
  private readonly urlFor: () => string;
  private readonly listeners = new Set<Listener>();
  private readonly statusListeners = new Set<StatusListener>();
  private readonly symbols = new Set<string>();
  private attempt = 0;
  private retryTimer: number | undefined;
  private stopped = true;

  constructor(urlFor: () => string) {
    this.urlFor = urlFor;
  }

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    this.open();
  }

  stop(): void {
    this.stopped = true;
    window.clearTimeout(this.retryTimer);
    const ws = this.ws;
    this.ws = null;
    ws?.close();
    this.setStatus('closed');
  }

  subscribe(symbol: string): void {
    this.symbols.add(symbol);
    this.send({ op: 'subscribe', symbols: [symbol] });
  }

  onMessage(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  onStatus(listener: StatusListener): () => void {
    this.statusListeners.add(listener);
    listener(this.status);
    return () => {
      this.statusListeners.delete(listener);
    };
  }

  private open(): void {
    this.setStatus('connecting');
    const ws = new WebSocket(this.urlFor());
    this.ws = ws;
    ws.onopen = () => {
      if (this.ws !== ws) return;
      this.attempt = 0;
      this.setStatus('open');
      if (this.symbols.size > 0) this.send({ op: 'subscribe', symbols: [...this.symbols] });
    };
    ws.onmessage = (event: MessageEvent) => {
      let msg: ServerMsg;
      try {
        msg = JSON.parse(String(event.data)) as ServerMsg;
      } catch {
        return;
      }
      for (const listener of this.listeners) listener(msg);
    };
    ws.onclose = () => {
      if (this.ws !== ws) return; // an old socket we already replaced
      this.ws = null;
      this.setStatus('closed');
      if (!this.stopped) this.scheduleReconnect();
    };
    ws.onerror = () => ws.close();
  }

  private scheduleReconnect(): void {
    const step = Math.min(30_000, 500 * 2 ** this.attempt);
    this.attempt += 1;
    const delay = step / 2 + Math.random() * (step / 2);
    this.retryTimer = window.setTimeout(() => this.open(), delay);
  }

  private send(payload: object): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(payload));
  }

  private setStatus(status: SocketStatus): void {
    this.status = status;
    for (const listener of this.statusListeners) listener(status);
  }
}

export function socketUrl(token: string | null): string {
  const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws';
  const query = token ? `?token=${encodeURIComponent(token)}` : '';
  return `${protocol}://${window.location.host}/ws${query}`;
}
