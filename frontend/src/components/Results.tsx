import { lazy, Suspense, useState } from 'react';
import {
  Activity,
  BookOpen,
  CalendarDays,
  Check,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CloudSun,
  ExternalLink,
  FileText,
  Flag,
  MapPin,
  Mountain,
  Paperclip,
  Route as RouteIcon,
  Sunrise,
  Timer,
  Wrench,
  X,
} from 'lucide-react';
import {
  dayLabel,
  duration,
  type Daylight,
  type Message,
  type Proposal,
  type Reading,
  type Route,
  type Source,
  type Workout,
} from '../types';
import { Mark, MetricStrip, RouteMap } from './Visuals';
const AnswerText = lazy(() => import('./AnswerText'));

export function sourceIcon(kind: string) {
  if (kind === 'Research' || kind === 'Web' || kind === 'PubMed') return BookOpen;
  if (kind === 'Daylight') return Sunrise;
  if (kind === 'Elevation') return Mountain;
  if (kind === 'Route') return MapPin;
  if (kind.includes('weather') || kind === 'Forecast') return CloudSun;
  if (kind === 'Activities') return Activity;
  return FileText;
}

export function Workouts({
  items,
  onComplete,
  onMove,
}: {
  items: Workout[];
  onComplete?: (id: string) => void;
  onMove?: (w: Workout) => void;
}) {
  if (!items.length)
    return (
      <p className="muted inner">Import recent runs and add a training window to schedule your first week.</p>
    );
  return (
    <div className="workout-list">
      {items.map((w) => (
        <div className="workout" key={w.id}>
          <div className="date-tile">
            <small>{dayLabel(w.date, { weekday: 'short' })}</small>
            <b>{w.date.slice(-2)}</b>
          </div>
          <div className="workout-main">
            <strong>{w.kind}</strong>
            <span>
              {w.start} · {w.distance_km} km · {duration(w.duration_min)}
            </span>
            <p>{w.purpose}</p>
          </div>
          {w.completed ? (
            <span className="success" title="Completed">
              <CircleCheck size={18} />
            </span>
          ) : (
            onComplete && (
              <div className="workout-actions">
                <button className="text-button" onClick={() => onMove?.(w)}>
                  Move
                </button>
                <button
                  className="icon-btn"
                  title="Mark complete"
                  aria-label={'Complete ' + w.kind + ' on ' + w.date}
                  onClick={() => onComplete(w.id)}
                >
                  <Check size={17} />
                </button>
              </div>
            )
          )}
        </div>
      ))}
    </div>
  );
}

function weatherLine(w: Reading | null) {
  if (!w) return 'Weather unavailable';
  return [
    w.temperature_c != null ? Math.round(w.temperature_c) + '°C' : null,
    w.precipitation_mm != null ? w.precipitation_mm + ' mm rain' : null,
    w.wind_kph != null ? Math.round(w.wind_kph) + ' km/h wind' : null,
    w.aqi != null ? 'EU AQI ' + Math.round(w.aqi) : null,
  ]
    .filter(Boolean)
    .join(' · ');
}
export function ChangeCard({
  p,
  onResolve,
}: {
  p: Proposal;
  onResolve: (p: Proposal, action: 'apply' | 'dismiss') => Promise<void>;
}) {
  const [working, setWorking] = useState(false);
  const act = async (action: 'apply' | 'dismiss') => {
    setWorking(true);
    try {
      await onResolve(p, action);
    } finally {
      setWorking(false);
    }
  };
  return (
    <section className="result-card change-card">
      <div className="card-title">
        <CalendarDays />
        <h3>Proposed workout change</h3>
      </div>
      {p.replay && (
        <span className="replay-label">
          Recorded {p.city_name || 'Madrid'} heat ·{' '}
          {dayLabel(p.recorded_at || '2024-07-28', { month: 'long', year: 'numeric' })}
        </span>
      )}
      <div className="comparison">
        {(
          [
            ['Original', p.before, p.before_weather],
            ['Proposed', p.after, p.after_weather],
          ] as const
        ).map(([label, w, r]) => (
          <div key={label}>
            <small>{label}</small>
            <strong>
              {dayLabel(w.date)} · {w.start}
            </strong>
            <span>
              {w.kind} · {w.distance_km} km
            </span>
            <p>{weatherLine(r)}</p>
          </div>
        ))}
      </div>
      <p>{p.reason}</p>
      {p.daylight && (
        <p>
          Daylight on the proposed date · {p.daylight.sunrise.slice(11, 16)}–{p.daylight.sunset.slice(11, 16)}{' '}
          local time. <SunCredit />
        </p>
      )}
      {p.source_url && (
        <p>
          <a className="source-link" href={p.source_url} target="_blank" rel="noreferrer">
            Weather source <ExternalLink size={13} />
          </a>
        </p>
      )}
      {p.status === 'pending' ? (
        <div className="button-row">
          <button className="primary" disabled={working} onClick={() => void act('apply')}>
            Apply change
          </button>
          <button className="secondary" disabled={working} onClick={() => void act('dismiss')}>
            Keep original
          </button>
        </div>
      ) : (
        <div className="status-line">
          {p.status === 'applied' ? <Check size={16} /> : <X size={15} />}{' '}
          {p.status === 'applied'
            ? 'Applied to training calendar'
            : p.status === 'dismissed'
              ? 'Original workout kept'
              : 'Proposal expired'}
        </div>
      )}
    </section>
  );
}

export function RouteCard({ routes }: { routes: Route[] }) {
  const [index, setIndex] = useState(0);
  const r = routes[Math.min(index, routes.length - 1)];
  if (!r) return null;
  return (
    <section className="result-card route-result">
      <div className="card-title">
        <RouteIcon />
        <h3>{r.name}</h3>
        <span>{r.total_km} km</span>
      </div>
      <RouteMap route={r} />
      <div className="route-detail">
        <p>{r.description}</p>
        <small>
          {r.city_name && r.city_name + ' · '}
          {r.laps} {r.laps === 1 ? 'lap' : 'laps'} · {r.distance_km} km per circuit
        </small>
        {r.terrain && (
          <div className="terrain-reading">
            <strong>
              <Mountain size={15} /> Estimated ascent · {r.terrain.ascent_m} m
            </strong>
            <small>
              {r.terrain.ascent_per_km} m/km · {r.terrain.samples} terrain samples
              {r.terrain.missing > 0 && ' · ' + r.terrain.missing + ' missing'}
            </small>
            <small className="attribution">{r.terrain.attribution}</small>
          </div>
        )}
        <a className="source-link" href={r.source_url} target="_blank" rel="noreferrer">
          Route source <ExternalLink size={13} />
        </a>
        <small className="attribution">{r.attribution}</small>
      </div>
      {routes.length > 1 && (
        <div className="route-tabs">
          {routes.map((item, i) => (
            <button key={item.id} aria-pressed={i === index} onClick={() => setIndex(i)}>
              {item.name}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function SunCredit() {
  return (
    <a className="source-link" href="https://sunrise-sunset.org/" target="_blank" rel="noreferrer">
      Sunrise-Sunset.org <ExternalLink size={12} />
    </a>
  );
}

function DaylightCard({ day }: { day: Daylight }) {
  return (
    <section className="result-card daylight-result">
      <div className="card-title">
        <Sunrise />
        <h3>Daylight in {day.city}</h3>
      </div>
      <div className="daylight-body">
        <small>
          {dayLabel(day.date)} · {day.timezone}
        </small>
        <dl className="sun-times">
          <div>
            <dt>Sunrise</dt>
            <dd>{day.sunrise.slice(11, 16)}</dd>
          </div>
          <div>
            <dt>Sunset</dt>
            <dd>{day.sunset.slice(11, 16)}</dd>
          </div>
        </dl>
        {day.finish && (
          <p>
            {day.start}–{day.finish.slice(11, 16)} · {day.duration_min} min
            <br />
            {day.verdict}
          </p>
        )}
        <SunCredit />
      </div>
    </section>
  );
}

export function ChatMessage({
  m,
  onSource,
  onResolve,
  onPlan,
}: {
  m: Message;
  onSource: (s: Source) => void;
  onResolve: (p: Proposal, a: 'apply' | 'dismiss') => Promise<void>;
  onPlan: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  if (m.role === 'user')
    return (
      <article className="user-message">
        <div>{m.text || 'Attached files'}</div>
        {!!m.detail.attachments?.length && (
          <div className="chips">
            {m.detail.attachments.map((f) => (
              <span key={f.id}>
                <Paperclip size={13} />
                {f.name}
              </span>
            ))}
          </div>
        )}
      </article>
    );
  const { tools = [], sources = [], cards = {}, notices = [], status } = m.detail;
  const last = tools[tools.length - 1];
  return (
    <article className="assistant-message">
      <header className="author">
        <Mark size={26} />
        <b>RunPilot</b>
      </header>
      {tools.length > 0 && (
        <div className="tool-trace">
          <button aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
            <Wrench size={14} />
            {status === 'working' && last?.state === 'running' ? last.name : 'Tools used · ' + tools.length}
            {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          </button>
          {expanded && (
            <ol>
              {tools.map((t) => (
                <li key={t.id}>
                  <b>{t.name}</b>
                  <small>
                    {t.state} · {(t.elapsed_ms / 1000).toFixed(1)} s
                  </small>
                  <p>
                    {t.summary}
                    {t.result ? ' · ' + t.result : ''}
                  </p>
                  {t.mcp && (
                    <div className="mcp-call">
                      <span>
                        {t.mcp.scope === 'remote' ? 'Remote MCP' : 'Local MCP'} · {t.mcp.server} ·{' '}
                        {t.mcp.transport}
                      </span>
                      <code>{t.mcp.method}</code>
                      <details>
                        <summary>Call details</summary>
                        {t.mcp.endpoint && <p>{t.mcp.endpoint}</p>}
                        <dl>
                          {Object.entries(t.mcp.inputs).map(([k, v]) => (
                            <div key={k}>
                              <dt>{k}</dt>
                              <dd>{String(v)}</dd>
                            </div>
                          ))}
                        </dl>
                      </details>
                    </div>
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
      {m.text && (
        <div className="prose">
          <Suspense fallback={m.text}>
            <AnswerText text={m.text} sources={sources} onSource={onSource} />
          </Suspense>
        </div>
      )}
      {!m.text && status === 'working' && (
        <div className="working" aria-label="RunPilot is working">
          <i />
          <i />
          <i />
        </div>
      )}
      {notices.map((n, i) => (
        <p className="notice-inline" key={i}>
          {n}
        </p>
      ))}
      {cards.stats && (
        <div className="result-card">
          <div className="card-title">
            <Activity />
            <h3>Recent performance</h3>
          </div>
          <MetricStrip stats={cards.stats} />
        </div>
      )}
      {cards.plan && (
        <section className="result-card">
          <div className="card-title">
            <Flag />
            <h3>This week’s training</h3>
            <button className="text-button trailing" onClick={onPlan}>
              16-week plan <ChevronRight size={14} />
            </button>
          </div>
          <Workouts items={cards.plan.workouts} />
        </section>
      )}
      {cards.proposal && <ChangeCard p={cards.proposal} onResolve={onResolve} />}
      {cards.daylight && <DaylightCard day={cards.daylight} />}
      {cards.routes && <RouteCard routes={cards.routes} />}
      {cards.weather && (
        <details className="result-card weather-result">
          <summary>
            <CloudSun size={18} /> Training forecast · {cards.weather.city_name || 'Madrid'}{' '}
            <ChevronDown size={16} />
          </summary>
          <small>
            {cards.weather.stale ? 'Cached forecast' : 'Retrieved'} ·{' '}
            {new Date(cards.weather.at).toLocaleString()}
          </small>
          {cards.weather.checks.map((w, i) => (
            <p key={i}>
              <strong>
                {dayLabel(w.date)} {w.start}
              </strong>{' '}
              · {weatherLine(w.reading)}
            </p>
          ))}
        </details>
      )}
      {sources.length > 0 && (
        <div className="source-chips">
          {sources.map((s) => {
            const Icon = sourceIcon(s.kind);
            return (
              <button key={s.id} onClick={() => onSource(s)} title={s.title}>
                <Icon size={13} />
                {s.ref} · {s.kind}
              </button>
            );
          })}
        </div>
      )}
      {status === 'stopped' && (
        <small className="stopped">
          <Timer size={14} /> Response stopped
        </small>
      )}
    </article>
  );
}
