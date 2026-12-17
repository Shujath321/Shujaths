import { Style, Stroke, Fill, Circle as CircleStyle, Text } from 'ol/style';
import { CircuitSegment, StructureSummary } from '../models/electrical.model';

/**
 * Styling helpers for Multi-Circuit Visualization (OpenLayers).
 *
 * Every line section is drawn exactly once, on its real geometry. Nothing is offset or copied.
 *  - colour  -> the circuit (one palette entry per circuit, stable via display_order). A section
 *               carried by several circuits shows their colours as alternating stripes along
 *               the same single line.
 *  - dash    -> infrastructure: solid = overhead, long dash = underground, dots = unspecified
 *               (for a shared section an underground cable gets a thin dotted centre line)
 *  - width   -> voltage class (HV thicker than LV)
 *  - overlay -> connectivity: de-energized sections fade and get an amber stitch, out-of-service
 *               sections turn red, unverified sections get a grey stitch
 */

export const CIRCUIT_PALETTE = [
  '#38bdf8', '#f59e0b', '#a78bfa', '#34d399', '#f472b6', '#facc15',
  '#fb7185', '#2dd4bf', '#818cf8', '#fb923c', '#a3e635', '#22d3ee',
];

export type Emphasis = 'normal' | 'selected' | 'dimmed';

export function circuitColor(displayOrder: number): string {
  return CIRCUIT_PALETTE[Math.abs(displayOrder) % CIRCUIT_PALETTE.length];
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

/** Length of one colour stripe when several circuits share a section, in screen pixels. */
const STRIPE = 7;

/**
 * Styles for one line section. `colors` are the colours of the circuits to show on it (one
 * entry per circuit); with several, they alternate along the single line.
 */
export function sectionStyles(
  seg: CircuitSegment,
  colors: string[],
  emphasis: Emphasis = 'normal'
): Style[] {
  const alphaBase = emphasis === 'dimmed' ? 0.25 : 1;
  const width = ((seg.voltage_kv ?? 0) >= 1 ? 4 : 3) + (emphasis === 'selected' ? 2 : 0);
  const k = Math.max(1, colors.length);
  const styles: Style[] = [];

  if (emphasis === 'selected') {
    // soft halo so the selected circuit stands out from its neighbours
    styles.push(new Style({ stroke: new Stroke({ color: 'rgba(255,255,255,0.28)', width: width + 6 }) }));
  }

  let alpha = alphaBase;
  const out = seg.connectivity_status === 'OUT OF SERVICE';
  if (seg.connectivity_status === 'DE-ENERGIZED') alpha = alphaBase * 0.5;
  else if (seg.connectivity_status === 'UNVERIFIED') alpha = alphaBase * 0.7;

  if (out) {
    styles.push(new Style({ stroke: new Stroke({ color: withAlpha('#ef4444', alphaBase), width, lineDash: [6, 6] }) }));
  } else if (k === 1) {
    styles.push(new Style({
      stroke: new Stroke({ color: withAlpha(colors[0], alpha), width, lineDash: dashFor(seg.infrastructure_type) }),
    }));
  } else {
    const period = STRIPE * k;
    colors.forEach((c, i) => {
      styles.push(new Style({
        stroke: new Stroke({
          color: withAlpha(c, alpha),
          width,
          lineDash: [STRIPE, period - STRIPE],
          lineDashOffset: (period - i * STRIPE) % period,
        }),
      }));
    });
    if (seg.infrastructure_type === 'UNDERGROUND') {
      styles.push(new Style({ stroke: new Stroke({ color: withAlpha('#111827', alphaBase * 0.8), width: 1, lineDash: [1, 5] }) }));
    }
  }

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
