import { Style, Stroke, Fill, Circle as CircleStyle, Text } from 'ol/style';
import { CircuitSegment, StructureSummary } from '../models/electrical.model';

/**
 * Styling and geometry helpers for Multi-Circuit Visualization (OpenLayers).
 *
 * How a circuit is told apart on the map:
 *  - colour  -> the circuit itself (one palette entry per circuit, stable via display_order)
 *  - dash    -> infrastructure: solid = overhead, long dash = underground, dots = unspecified
 *  - width   -> voltage class (HV thicker than LV)
 *  - offset  -> circuits sharing the same section are drawn side by side
 *  - overlay -> connectivity: de-energized sections fade and get an amber stitch, out-of-service
 *               sections turn red, unverified sections get a grey stitch
 */

export const CIRCUIT_PALETTE = [
  '#38bdf8', '#f59e0b', '#a78bfa', '#34d399', '#f472b6', '#facc15',
  '#fb7185', '#2dd4bf', '#818cf8', '#fb923c', '#a3e635', '#22d3ee',
];

/** Gap between circuits that share a section, in EPSG:3857 map units (~metres). */
export const PARALLEL_RUN_SPACING = 4;

export type Emphasis = 'normal' | 'selected' | 'dimmed';

export function circuitColor(displayOrder: number): string {
  return CIRCUIT_PALETTE[Math.abs(displayOrder) % CIRCUIT_PALETTE.length];
}

/** Lighten a #rrggbb colour towards white; run 1 keeps the base colour. */
export function runShade(color: string, run: number): string {
  if (run <= 1) return color;
  const amount = Math.min(0.55, 0.3 * (run - 1));
  const n = parseInt(color.slice(1), 16);
  const mix = (c: number) => Math.round(c + (255 - c) * amount);
  const r = mix((n >> 16) & 255), g = mix((n >> 8) & 255), b = mix(n & 255);
  return `rgb(${r}, ${g}, ${b})`;
}

function withAlpha(color: string, alpha: number): string {
  if (color.startsWith('#')) {
    const n = parseInt(color.slice(1), 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
  }
  return color.replace('rgb(', 'rgba(').replace(')', `, ${alpha})`);
}

function dashFor(infra: string): number[] | undefined {
  if (infra === 'UNDERGROUND') return [10, 6];
  if (infra === 'UNSPECIFIED') return [2, 6];
  return undefined; // overhead: solid
}

export function segmentStyles(
  seg: CircuitSegment,
  color: string,
  run: number,
  emphasis: Emphasis = 'normal'
): Style[] {
  const alphaBase = emphasis === 'dimmed' ? 0.25 : 1;
  const width = ((seg.voltage_kv ?? 0) >= 1 ? 4 : 3) + (emphasis === 'selected' ? 2 : 0);
  const dash = dashFor(seg.infrastructure_type);
  const shade = runShade(color, run);

  let stroke = shade;
  let alpha = alphaBase;
  let lineDash = dash;
  const styles: Style[] = [];

  if (emphasis === 'selected') {
    // soft halo so the selected circuit stands out from its neighbours
    styles.push(new Style({ stroke: new Stroke({ color: 'rgba(255,255,255,0.28)', width: width + 6 }) }));
  }

  switch (seg.connectivity_status) {
    case 'OUT OF SERVICE':
      stroke = '#ef4444';
      lineDash = [6, 6];
      break;
    case 'DE-ENERGIZED':
      alpha = alphaBase * 0.5;
      break;
    case 'UNVERIFIED':
      alpha = alphaBase * 0.7;
      break;
    default:
      break;
  }

  styles.push(new Style({ stroke: new Stroke({ color: withAlpha(stroke, alpha), width, lineDash }) }));

  if (emphasis !== 'dimmed') {
    if (seg.connectivity_status === 'DE-ENERGIZED') {
      styles.push(new Style({ stroke: new Stroke({ color: '#fbbf24', width: 1.5, lineDash: [3, 9] }) }));
    } else if (seg.connectivity_status === 'UNVERIFIED') {
      styles.push(new Style({ stroke: new Stroke({ color: '#9ca3af', width: 1.5, lineDash: [2, 10] }) }));
    }
  }
  return styles;
}

export function structureStyles(s: StructureSummary, selected: boolean): Style[] {
  const n = s.circuit_count;
  const radius = 6 + Math.min(n, 4) * 1.5;
  const fill = n === 0 ? '#6b7280' : n === 1 ? '#6366f1' : '#f59e0b';
  const styles: Style[] = [];
  if (selected) {
    styles.push(new Style({
      image: new CircleStyle({
        radius: radius + 8,
        stroke: new Stroke({ color: '#38bdf8', width: 2.5, lineDash: [4, 4] }),
        fill: new Fill({ color: 'rgba(56,189,248,0.2)' }),
      }),
    }));
  }
  styles.push(new Style({
    image: new CircleStyle({
      radius,
      fill: new Fill({ color: fill }),
      stroke: new Stroke({ color: '#ffffff', width: 2 }),
    }),
    text: n >= 1 ? new Text({
      text: String(n),
      fill: new Fill({ color: '#ffffff' }),
      font: 'bold 10px sans-serif',
    }) : undefined,
  }));
  return styles;
}

/** Shift a polyline sideways by `distance` map units (positive = left of travel direction). */
export function offsetCoords(coords: number[][], distance: number): number[][] {
  if (coords.length < 2 || distance === 0) return coords.map(c => [...c]);
  return coords.map((p, i) => {
    const prev = coords[Math.max(0, i - 1)];
    const next = coords[Math.min(coords.length - 1, i + 1)];
    const dx = next[0] - prev[0];
    const dy = next[1] - prev[1];
    const len = Math.hypot(dx, dy) || 1;
    return [p[0] + (-dy / len) * distance, p[1] + (dx / len) * distance];
  });
}

/** Total length of a polyline in map units. */
export function polylineLength(coords: number[][]): number {
  let len = 0;
  for (let i = 1; i < coords.length; i++) {
    len += Math.hypot(coords[i][0] - coords[i - 1][0], coords[i][1] - coords[i - 1][1]);
  }
  return len;
}

/**
 * Sideways offset of lane `lane` (0-based) out of `count` circuits sharing one section, centred
 * on the route. The gap shrinks on short sections so the lanes never fan out wider than the
 * section is long.
 */
export function laneOffset(lane: number, count: number, sectionLength: number): number {
  if (count <= 1) return 0;
  const spacing = Math.min(PARALLEL_RUN_SPACING, (0.4 * sectionLength) / (count - 1));
  return (lane - (count - 1) / 2) * spacing;
}

export function connectivityBadgeClass(status: string | undefined): string {
  switch (status) {
    case 'ENERGIZED':
    case 'CONNECTED':
      return 'bg-emerald-900/60 text-emerald-300 border border-emerald-700/50';
    case 'PARTIALLY ENERGIZED':
    case 'DE-ENERGIZED':
      return 'bg-amber-900/60 text-amber-300 border border-amber-700/50';
    case 'OUT OF SERVICE':
    case 'DISCONNECTED':
      return 'bg-rose-900/60 text-rose-300 border border-rose-700/50';
    default:
      return 'bg-slate-700/60 text-slate-300 border border-slate-500/50'; // UNVERIFIED / unknown
  }
}
