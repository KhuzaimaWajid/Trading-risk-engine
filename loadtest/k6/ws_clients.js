// WebSocket fan-out load test: N simulated browsers subscribe to live prices.
//
// Measures, per run:
//   ws_connect_ok     share of connections the server accepted (HTTP 101)
//   tick_latency_ms   ingest -> browser time: Date.now() minus the tick's "it" field
//                     (when the ingestor received the trade). k6 and the ingestor must
//                     run on the same machine so they share one clock.
//   ticks_received    every price message delivered, and the rate per second
//   ws_server_closes  sockets the server closed on its own (1013 = slow client)
//
// Run one step:   k6 run -e VUS=500 loadtest/k6/ws_clients.js
// Run the ladder: ./loadtest/run_ladder.sh

import exec from 'k6/execution';
import { check } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';
import ws from 'k6/ws';

const VUS = Number(__ENV.VUS || 100);
const RAMP_S = Number(__ENV.RAMP_S || 20);
const HOLD_S = Number(__ENV.HOLD || 60);
const WS_URL = __ENV.WS_URL || 'ws://localhost:8000/ws';
const SYMBOLS = (__ENV.SYMBOLS || 'BTCUSDT,ETHUSDT').split(',').map((s) => s.trim());
const OUT = __ENV.OUT || `results/vus-${VUS}.json`;
const TOTAL_MS = (RAMP_S + HOLD_S) * 1000;

const connectOk = new Rate('ws_connect_ok');
const latency = new Trend('tick_latency_ms', true);
const ticks = new Counter('ticks_received');
const serverCloses = new Counter('ws_server_closes');

export const options = {
  scenarios: {
    clients: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: `${RAMP_S}s`, target: VUS },
        { duration: `${HOLD_S}s`, target: VUS },
      ],
      gracefulRampDown: '5s',
      gracefulStop: '10s',
    },
  },
  thresholds: {
    ws_connect_ok: ['rate>0.99'],
  },
  summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  // Every VU keeps one socket open until the end of the test, like a browser tab.
  const elapsed = Date.now() - exec.scenario.startTime;
  const holdMs = Math.max(1000, TOTAL_MS - elapsed);
  let closedByUs = false;

  const res = ws.connect(WS_URL, {}, (socket) => {
    socket.on('open', () => {
      socket.send(JSON.stringify({ op: 'subscribe', symbols: SYMBOLS }));
    });
    socket.on('message', (raw) => {
      let msg;
      try {
        msg = JSON.parse(raw);
      } catch (_) {
        return;
      }
      if (msg.type !== 'tick') return;
      ticks.add(1);
      if (msg.it > 0) latency.add(Date.now() - msg.it);
    });
    socket.on('close', () => {
      if (!closedByUs) serverCloses.add(1);
    });
    socket.setTimeout(() => {
      closedByUs = true;
      socket.close();
    }, holdMs);
  });

  const ok = check(res, { 'connected (101)': (r) => r !== undefined && r.status === 101 });
  connectOk.add(ok);
}

export function handleSummary(data) {
  const m = data.metrics;
  const lat = m.tick_latency_ms ? m.tick_latency_ms.values : {};
  const round = (v) => (typeof v === 'number' ? Math.round(v * 10) / 10 : null);
  const summary = {
    clients: VUS,
    hold_seconds: HOLD_S,
    connect_ok_rate: m.ws_connect_ok ? Math.round(m.ws_connect_ok.values.rate * 10000) / 10000 : 0,
    ticks_received: m.ticks_received ? m.ticks_received.values.count : 0,
    ticks_per_second: m.ticks_received ? round(m.ticks_received.values.rate) : 0,
    latency_ms: {
      avg: round(lat.avg),
      p50: round(lat.med),
      p95: round(lat['p(95)']),
      p99: round(lat['p(99)']),
      max: round(lat.max),
    },
    server_closes: m.ws_server_closes ? m.ws_server_closes.values.count : 0,
    finished_at: new Date().toISOString(),
  };
  const text = JSON.stringify(summary, null, 2);
  return { stdout: `${text}\n`, [OUT]: text };
}
