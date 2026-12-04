import { useEffect, useRef, useState, type RefObject } from 'react';
import { CHART_WINDOW_MS } from '../../config';
import { num, price as fmtPrice, utcTime } from '../../lib/format';
import type { Position } from '../../types/api';
import type { TickPoint } from './usePriceStream';

interface Props {
  ticks: TickPoint[];
  version: number;
  positions: Position[];
  previewStop: number | null;
}

interface Range {
  lo: number;
  hi: number;
}

const AXIS_W = 84;
const AXIS_H = 28;
const FONT = '500 12px Inter, ui-sans-serif, system-ui, sans-serif';

export function PriceChart({ ticks, version, positions, previewStop }: Props) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const rangeRef = useRef<Range | null>(null);
  const seriesRef = useRef<TickPoint[] | null>(null);
  const [size, setSize] = useState({ w: 800, h: 380 });

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return undefined;
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;
      setSize({
        w: Math.max(240, Math.floor(entry.contentRect.width)),
        h: Math.max(160, Math.floor(entry.contentRect.height)),
      });
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    if (seriesRef.current !== ticks) {
      rangeRef.current = null; // new symbol or reloaded history: rescale at once
      seriesRef.current = ticks;
    }
    draw(canvas, size.w, size.h, ticks, positions, previewStop, rangeRef);
  }, [ticks, version, size, positions, previewStop]);

  return (
    <div ref={wrapRef} className="chart-wrap">
      <canvas ref={canvasRef} style={{ width: `${size.w}px`, height: `${size.h}px` }} />
    </div>
  );
}

function lowerBound(ticks: TickPoint[], t: number): number {
  let lo = 0;
  let hi = ticks.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (ticks[mid]!.t < t) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function niceStep(span: number): number {
  const raw = span / 5;
  const exp = 10 ** Math.floor(Math.log10(raw));
  const m = raw / exp;
  return (m < 1.5 ? 1 : m < 2.25 ? 2 : m < 3.5 ? 2.5 : m < 7.5 ? 5 : 10) * exp;
}

function dashed(g: CanvasRenderingContext2D, width: number, y: number, color: string, dash: number[]): void {
  g.setLineDash(dash);
  g.strokeStyle = color;
  g.lineWidth = 1.5;
  g.beginPath();
  g.moveTo(0, Math.round(y) + 0.5);
  g.lineTo(width, Math.round(y) + 0.5);
  g.stroke();
  g.setLineDash([]);
}

function tag(g: CanvasRenderingContext2D, x: number, y: number, text: string, bg: string, fg: string): void {
  g.font = '700 11.5px Inter, ui-sans-serif, system-ui, sans-serif';
  const w = g.measureText(text).width + 14;
  g.beginPath();
  g.roundRect(x, y - 10, w, 20, 5);
  g.fillStyle = bg;
  g.fill();
  g.fillStyle = fg;
  g.textAlign = 'left';
  g.textBaseline = 'middle';
  g.fillText(text, x + 7, y + 0.5);
}

function draw(
  canvas: HTMLCanvasElement,
  w: number,
  h: number,
  ticks: TickPoint[],
  positions: Position[],
  previewStop: number | null,
  rangeRef: RefObject<Range | null>,
): void {
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const g = canvas.getContext('2d');
  if (!g) return;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  g.font = FONT;

  const last = ticks[ticks.length - 1];
  if (!last) {
    g.fillStyle = '#5a6377';
    g.fillText('Waiting for trades…', 16, 28);
    return;
  }

  const plotW = w - AXIS_W;
  const plotH = h - AXIS_H;
  const tStart = last.t - CHART_WINDOW_MS;
  const tEnd = last.t + 3000;
  const first = Math.max(0, lowerBound(ticks, tStart) - 1);
  const firstTick = ticks[first]!;

  let lo = Number.POSITIVE_INFINITY;
  let hi = Number.NEGATIVE_INFINITY;
  for (let i = first; i < ticks.length; i++) {
    const p = ticks[i]!.p;
    if (p < lo) lo = p;
    if (p > hi) hi = p;
  }
  for (const pos of positions) {
    for (const v of [num(pos.entry_price), num(pos.stop_price)]) {
      lo = Math.min(lo, v);
      hi = Math.max(hi, v);
    }
  }
  if (previewStop !== null && previewStop > 0) {
    lo = Math.min(lo, previewStop);
    hi = Math.max(hi, previewStop);
  }
  const pad = (hi - lo) * 0.12 + last.p * 0.0002;
  const target = { lo: lo - pad, hi: hi + pad };
  const prev = rangeRef.current;
  // Grow at once (never cut off a new low/high), shrink slowly (no jitter).
  const range = prev
    ? {
        lo: target.lo < prev.lo ? target.lo : prev.lo + (target.lo - prev.lo) * 0.08,
        hi: target.hi > prev.hi ? target.hi : prev.hi + (target.hi - prev.hi) * 0.08,
      }
    : target;
  rangeRef.current = range;

  const X = (t: number) => ((t - tStart) / (tEnd - tStart)) * plotW;
  const Y = (p: number) => 8 + ((range.hi - p) / (range.hi - range.lo)) * (plotH - 16);
  const lastY = Y(last.p);

  // price grid + axis
  const step = niceStep(range.hi - range.lo);
  const decimals = step < 1 ? 2 : 0;
  g.textBaseline = 'middle';
  for (let v = Math.ceil(range.lo / step) * step; v <= range.hi; v += step) {
    const y = Math.round(Y(v)) + 0.5;
    if (y < 6 || y > plotH - 6) continue;
    g.strokeStyle = 'rgba(255,255,255,0.05)';
    g.lineWidth = 1;
    g.beginPath();
    g.moveTo(0, y);
    g.lineTo(plotW, y);
    g.stroke();
    if (Math.abs(y - lastY) > 14) {
      g.fillStyle = '#5a6377';
      g.textAlign = 'left';
      g.fillText(v.toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals }), plotW + 10, y);
    }
  }

  // time grid every 15 s (UTC)
  g.textAlign = 'center';
  g.textBaseline = 'alphabetic';
  for (let t = Math.ceil(tStart / 15000) * 15000; t <= tEnd; t += 15000) {
    const x = Math.round(X(t)) + 0.5;
    if (x < 30 || x > plotW - 30) continue;
    g.strokeStyle = 'rgba(255,255,255,0.035)';
    g.beginPath();
    g.moveTo(x, 0);
    g.lineTo(x, plotH);
    g.stroke();
    g.fillStyle = '#5a6377';
    g.fillText(utcTime(t), x, h - 9);
  }

  g.save();
  g.beginPath();
  g.rect(0, 0, plotW, plotH);
  g.clip();

  // shaded risk zone between each position's entry and stop
  for (const pos of positions) {
    const ya = Y(num(pos.entry_price));
    const yb = Y(num(pos.stop_price));
    const x0 = Math.max(0, X(Date.parse(pos.opened_at)));
    g.fillStyle = 'rgba(240,68,68,0.08)';
    g.fillRect(x0, Math.min(ya, yb), plotW - x0, Math.abs(yb - ya));
  }

  const line = new Path2D();
  line.moveTo(X(firstTick.t), Y(firstTick.p));
  for (let i = first + 1; i < ticks.length; i++) {
    const tick = ticks[i]!;
    line.lineTo(X(tick.t), Y(tick.p));
  }
  const area = new Path2D(line);
  area.lineTo(X(last.t), plotH);
  area.lineTo(X(firstTick.t), plotH);
  area.closePath();
  const gradient = g.createLinearGradient(0, 0, 0, plotH);
  gradient.addColorStop(0, 'rgba(91,156,255,0.22)');
  gradient.addColorStop(1, 'rgba(91,156,255,0)');
  g.fillStyle = gradient;
  g.fill(area);
  g.strokeStyle = '#5b9cff';
  g.lineWidth = 2;
  g.lineJoin = 'round';
  g.stroke(line);

  dashed(g, plotW, lastY, 'rgba(232,236,244,0.25)', [2, 4]);
  for (const pos of positions) {
    dashed(g, plotW, Y(num(pos.entry_price)), 'rgba(34,197,94,0.9)', [6, 5]);
    dashed(g, plotW, Y(num(pos.stop_price)), 'rgba(240,68,68,0.9)', [6, 5]);
  }
  if (previewStop !== null && previewStop > 0) dashed(g, plotW, Y(previewStop), 'rgba(245,165,36,0.95)', [4, 4]);
  g.restore();

  for (const pos of positions) {
    tag(g, 10, Y(num(pos.entry_price)) - 14, `${pos.side} ${num(pos.qty)} @ ${fmtPrice(num(pos.entry_price))}`, 'rgba(34,197,94,0.18)', '#4ade80');
    tag(g, 10, Y(num(pos.stop_price)) + 14, `STOP ${fmtPrice(num(pos.stop_price))} · risk $${num(pos.risk).toFixed(2)}`, 'rgba(240,68,68,0.2)', '#ff8a8a');
  }
  if (previewStop !== null && previewStop > 0) {
    tag(g, 10, Y(previewStop) + 14, `NEW ORDER STOP ${fmtPrice(previewStop)}`, 'rgba(245,165,36,0.18)', '#f5b544');
  }

  // last price on the axis
  const ly = Math.min(Math.max(lastY, 11), plotH - 11);
  g.beginPath();
  g.roundRect(plotW + 4, ly - 11, AXIS_W - 8, 22, 5);
  g.fillStyle = '#3b6fd8';
  g.fill();
  g.fillStyle = '#fff';
  g.font = '700 12px Inter, ui-sans-serif, system-ui, sans-serif';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(fmtPrice(last.p), plotW + AXIS_W / 2, ly + 0.5);
}
