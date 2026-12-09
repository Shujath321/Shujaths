import { Style, Stroke, Fill, Circle as CircleStyle } from 'ol/style';

/**
 * Utility functions for Map marker styling, badge styling, and HTML popups.
 * Built for OpenLayers (ol).
 */

export function getNodeColor(type: string): string {
  const t = (type || '').toLowerCase();
  if (t.includes('fuse')) return '#f43f5e';               // Rose/Red
  if (t.includes('transformer')) return '#f59e0b';        // Amber/Orange
  if (t.includes('air cb') || t.includes('air circuit')) return '#0284c7'; // Sky Blue
  if (t.includes('breaker') || t.includes('mccb')) return '#38bdf8';       // Light Sky
  if (t.includes('load break') || t.includes('sfu')) return '#a855f7';     // Violet
  if (t.includes('switch') || t.includes('abs')) return '#8b5cf6';         // Purple
  if (t.includes('coupler')) return '#d97706';            // Amber Dark
  if (t.includes('bus')) return '#eab308';                // Yellow
  if (t.includes('line') || t.includes('cable')) return '#06b6d4';         // Cyan
  if (t.includes('pole')) return '#6366f1';               // Indigo
  if (t.includes('boundary') || t.includes('structure')) return '#ec4899'; // Pink
  if (t.includes('substation')) return '#10b981';         // Emerald
  return '#3b82f6';                                       // Blue default
}

export function getBadgeClass(type: string): string {
  const t = (type || '').toLowerCase();
  if (t.includes('fuse')) return 'bg-rose-900/60 text-rose-300 border border-rose-700/50';
  if (t.includes('transformer')) return 'bg-amber-900/60 text-amber-300 border border-amber-700/50';
  if (t.includes('air cb') || t.includes('air circuit')) return 'bg-sky-900/60 text-sky-300 border border-sky-700/50';
  if (t.includes('breaker') || t.includes('mccb')) return 'bg-cyan-900/60 text-cyan-300 border border-cyan-700/50';
  if (t.includes('load break') || t.includes('sfu')) return 'bg-violet-900/60 text-violet-300 border border-violet-700/50';
  if (t.includes('switch') || t.includes('abs')) return 'bg-purple-900/60 text-purple-300 border border-purple-700/50';
  if (t.includes('coupler')) return 'bg-amber-800/60 text-amber-200 border border-amber-600/50';
  if (t.includes('bus')) return 'bg-yellow-900/60 text-yellow-300 border border-yellow-700/50';
  if (t.includes('line') || t.includes('cable')) return 'bg-teal-900/60 text-teal-300 border border-teal-700/50';
  if (t.includes('pole')) return 'bg-indigo-900/60 text-indigo-300 border border-indigo-700/50';
  if (t.includes('boundary') || t.includes('structure')) return 'bg-pink-900/60 text-pink-300 border border-pink-700/50';
  if (t.includes('substation')) return 'bg-emerald-900/60 text-emerald-300 border border-emerald-700/50';
  return 'bg-blue-900/60 text-blue-300 border border-blue-700/50';
}

export function createPopupHtml(item: any): string {
  const isHealthy = item.status === 'CLOSED' || item.status === 'IN SERVICE';
  const statusBg = isHealthy ? '#dcfce7' : '#fee2e2';
  const statusColor = isHealthy ? '#166534' : '#991b1b';

  return `
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; min-width: 180px; padding: 2px;">
      <div style="font-size: 13px; font-weight: 700; color: #0f172a; margin-bottom: 2px;">${item.id}</div>
      <div style="font-size: 11px; color: #475569; margin-bottom: 6px;">${item.name || ''}</div>
      <div style="display: flex; gap: 4px; margin-bottom: 6px;">
        <span style="background: #e2e8f0; color: #1e293b; font-size: 10px; font-weight: 600; padding: 1px 6px; border-radius: 4px; text-transform: uppercase;">${item.type}</span>
        <span style="background: ${statusBg}; color: ${statusColor}; font-size: 10px; font-weight: 600; padding: 1px 6px; border-radius: 4px;">${item.status || 'CLOSED'}</span>
      </div>
      <div style="font-size: 11px; color: #334155; line-height: 1.5; border-top: 1px solid #e2e8f0; padding-top: 4px;">
        <div><b>Voltage:</b> ${item.voltage || 11.0} kV</div>
        ${item.rating_a ? `<div><b>Rating:</b> ${item.rating_a} A</div>` : ''}
        ${item.rated_kva ? `<div><b>Capacity:</b> ${item.rated_kva} kVA</div>` : ''}
        ${item.table_name ? `<div><b>Table:</b> <code style="font-size: 10px; background: #f1f5f9; padding: 1px 4px; border-radius: 2px;">${item.table_name}</code></div>` : ''}
      </div>
    </div>
  `;
}

// ----------------- Dotted OpenLayers Styles -----------------

export function getDottedLineStyle(color: string = '#06b6d4'): Style {
  return new Style({
    stroke: new Stroke({
      color: color,
      width: 2.5,
      lineDash: [3, 6],
    }),
  });
}

export function getDottedEnergizedLineStyle(): Style {
  return new Style({
    stroke: new Stroke({
      color: '#10b981',
      width: 4,
      lineDash: [4, 6],
    }),
  });
}

export const DOTTED_BOUNDARY_STYLE = new Style({
  stroke: new Stroke({
    color: '#ec4899',
    width: 2,
    lineDash: [4, 4],
  }),
  fill: new Fill({
    color: 'rgba(236, 72, 153, 0.15)',
  }),
});

export function getPointDotStyle(color: string, radius: number = 7): Style {
  return new Style({
    image: new CircleStyle({
      radius: radius,
      fill: new Fill({ color: color }),
      stroke: new Stroke({ color: '#ffffff', width: 2 }),
    }),
  });
}

export function getSearchDottedRingStyle(): Style[] {
  return [
    new Style({
      image: new CircleStyle({
        radius: 16,
        stroke: new Stroke({
          color: '#38bdf8',
          width: 2.5,
          lineDash: [4, 4],
        }),
        fill: new Fill({
          color: 'rgba(56, 189, 248, 0.2)',
        }),
      }),
    }),
  ];
}

export function getEnergizedRingStyle(): Style {
  return new Style({
    image: new CircleStyle({
      radius: 11,
      stroke: new Stroke({
        color: '#10b981',
        width: 3,
        lineDash: [3, 3],
      }),
      fill: new Fill({
        color: 'rgba(16, 185, 129, 0.35)',
      }),
    }),
  });
}
