import { useCallback, useEffect, useState } from 'react';
import { api } from '../../lib/http';
import type { MarketSocket } from '../../lib/ws';
import type { Fill, Position, RiskSnapshot } from '../../types/api';

interface AccountData {
  risk: RiskSnapshot | null;
  positions: Position[];
  fills: Fill[];
  error: string | null;
  refresh: () => Promise<void>;
}

/** Risk, open positions and fills for one account. Reloads when the server pushes a
 * fill or status event for this account, and every 15 s as a fallback. */
export function useAccountData(accountId: number | null, socket: MarketSocket): AccountData {
  const [risk, setRisk] = useState<RiskSnapshot | null>(null);
  const [positions, setPositions] = useState<Position[]>([]);
  const [fills, setFills] = useState<Fill[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (accountId === null) return;
    try {
      const [r, p, f] = await Promise.all([
        api<RiskSnapshot>(`/accounts/${accountId}/risk`),
        api<Position[]>(`/accounts/${accountId}/positions`),
        api<Fill[]>(`/accounts/${accountId}/fills?limit=20`),
      ]);
      setRisk(r);
      setPositions(p);
      setFills(f);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'could not load the account');
    }
  }, [accountId]);

  useEffect(() => {
    void refresh();
    const off = socket.onMessage((msg) => {
      if ((msg.type === 'fill' || msg.type === 'account') && msg.account_id === accountId) void refresh();
    });
    const timer = window.setInterval(() => void refresh(), 15_000);
    return () => {
      off();
      window.clearInterval(timer);
    };
  }, [refresh, socket, accountId]);

  return { risk, positions, fills, error, refresh };
}
