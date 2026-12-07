import { lazy, Suspense } from 'react';
import type { Route, Stats } from '../types';

const MapCanvas = lazy(() => import('./MapCanvas'));

export function Mark({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} aria-hidden="true" viewBox="0 0 42 42" fill="none">
      <g transform="rotate(-32 21 21)" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round">
        <path d="M5 23v-3a11 11 0 0 1 11-11h11a9 9 0 0 1 0 18H15" />
        <path d="M9.5 24v-3a7.5 7.5 0 0 1 7.5-7.5h10a4.5 4.5 0 1 1 0 9H16" />
        <path d="M14 25v-3a4 4 0 0 1 4-4h9M10 31.5h15" />
      </g>
    </svg>
  );
}

export function VolumeChart({ values, large = false }: { values: number[]; large?: boolean }) {
  const max = Math.max(...values, 1);
  const pts = values.map((y, i) => [5 + (i * 150) / Math.max(values.length - 1, 1), 44 - (y / max) * 32]);
  const path = pts.map(([x, y], i) => (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1)).join(' ');
  return (
    <svg
      className={'volume-chart' + (large ? ' large' : '')}
      viewBox="0 0 162 52"
      role="img"
      aria-label={'Weekly distances, oldest first: ' + values.join(', ') + ' kilometres'}
    >
      {[12, 27, 42].map((y) => (
        <path key={y} d={'M0 ' + y + 'H162'} stroke="currentColor" opacity=".12" strokeDasharray="2 4" />
      ))}
      <path d={path + ' L155 49 L5 49 Z'} fill="currentColor" opacity=".08" />
      <path d={path} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
      {pts.length > 0 && (
        <circle cx={pts[pts.length - 1][0]} cy={pts[pts.length - 1][1]} r="3" fill="currentColor" />
      )}
    </svg>
  );
}

export function MetricStrip({ stats }: { stats: Stats }) {
  return (
    <div className="metric-strip">
      <div>
        <small>Weekly distance</small>
        <strong>
          {stats.weekly_average} <i>km</i>
        </strong>
      </div>
      <div>
        <small>Average pace</small>
        <strong>
          {stats.avg_pace} <i>/km</i>
        </strong>
      </div>
      <div>
        <small>Longest run</small>
        <strong>
          {stats.longest_km} <i>km</i>
        </strong>
      </div>
      <VolumeChart values={stats.weekly_km} />
    </div>
  );
}

export function RouteMap({ route }: { route: Route }) {
  return (
    <Suspense fallback={<div className="route-map map-loading">Loading route map…</div>}>
      <MapCanvas route={route} />
    </Suspense>
  );
}
