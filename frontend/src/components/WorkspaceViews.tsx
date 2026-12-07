import { useEffect, useRef, useState, type ReactNode } from 'react';
import {
  Activity,
  BookOpen,
  CalendarDays,
  ChevronRight,
  Download,
  ExternalLink,
  Flag,
  MapPin,
  Plus,
  SlidersHorizontal,
  Upload,
  X,
} from 'lucide-react';
import {
  api,
  DAYS,
  dayLabel,
  duration,
  errorText,
  type Profile,
  type Proposal,
  type Source,
  type WindowSlot,
  type Workout,
  type Workspace,
} from '../types';
import { ChangeCard, RouteCard, Workouts, sourceIcon } from './Results';
import { MetricStrip } from './Visuals';

export function Overlay({
  title,
  children,
  onClose,
  drawer = false,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  drawer?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={drawer ? 'overlay drawer' : 'overlay modal'}
      onCancel={onClose}
      onClick={(e) => {
        if (
          e.target === ref.current &&
          (e.clientX < ref.current.getBoundingClientRect().left ||
            e.clientX > ref.current.getBoundingClientRect().right ||
            e.clientY < ref.current.getBoundingClientRect().top ||
            e.clientY > ref.current.getBoundingClientRect().bottom)
        )
          onClose();
      }}
    >
      <header className="overlay-head">
        <h2>{title}</h2>
        <button className="icon-btn" aria-label="Close" onClick={onClose}>
          <X size={19} />
        </button>
      </header>
      {children}
    </dialog>
  );
}

export function SourceDrawer({
  source: s,
  profile,
  onClose,
}: {
  source: Source;
  profile: string;
  onClose: () => void;
}) {
  const Icon = sourceIcon(s.kind);
  return (
    <Overlay title="Source details" drawer onClose={onClose}>
      <div className="drawer-body">
        <div className="source-kind">
          <Icon size={16} /> {s.kind}
          {s.ref ? ' · Source ' + s.ref : ''}
        </div>
        <h3>{s.title}</h3>
        <span className="muted">{s.section}</span>
        {s.excerpt && <blockquote>{s.excerpt}</blockquote>}
        {s.context && <p>{s.context}</p>}
        {s.attribution && <small>{s.attribution}</small>}
        {s.url && (
          <a className="secondary source-open" href={s.url} target="_blank" rel="noreferrer">
            Open original source <ExternalLink size={15} />
          </a>
        )}
        {s.file_id && (
          <a
            className="secondary source-open"
            href={'/api/attachments/' + s.file_id + '?profile=' + profile}
            target="_blank"
            rel="noreferrer"
          >
            Open attachment <ExternalLink size={15} />
          </a>
        )}
      </div>
    </Overlay>
  );
}

export function Settings({
  profile,
  onClose,
  onSaved,
}: {
  profile: Profile;
  onClose: () => void;
  onSaved: (p: Proposal | null) => void;
}) {
  const [race, setRace] = useState(profile.race_date),
    [goal, setGoal] = useState(profile.goal_minutes);
  const [windows, setWindows] = useState<WindowSlot[]>(profile.availability.map((w) => ({ ...w })));
  const [working, setWorking] = useState(false),
    [error, setError] = useState('');
  const change = (i: number, patch: Partial<WindowSlot>) =>
    setWindows((w) => w.map((row, j) => (i === j ? { ...row, ...patch } : row)));
  async function save() {
    setWorking(true);
    setError('');
    try {
      const result = await api<{ proposal: Proposal | null }>('profile/' + profile.id, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ race_date: race, goal_minutes: goal, availability: windows }),
      });
      onSaved(result.proposal);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setWorking(false);
    }
  }
  return (
    <Overlay title="Training settings" onClose={onClose}>
      <form
        className="settings"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <div className="form-grid">
          <label>
            Race date
            <input type="date" value={race} required onChange={(e) => setRace(e.target.value)} />
          </label>
          <label>
            Goal time in minutes
            <input
              type="number"
              min={60}
              max={1440}
              required
              value={goal}
              onChange={(e) => setGoal(Number(e.target.value))}
            />
          </label>
        </div>
        <h3>Weekly availability</h3>
        <p className="muted">Training windows in {profile.city_name} local time.</p>
        <div className="window-list">
          {windows.map((w, i) => (
            <div className="window-row" key={i}>
              <select
                aria-label={'Day for window ' + (i + 1)}
                value={w.day}
                onChange={(e) => change(i, { day: Number(e.target.value) })}
              >
                {DAYS.map((d, j) => (
                  <option key={d} value={j}>
                    {d}
                  </option>
                ))}
              </select>
              <input
                aria-label="Window start"
                type="time"
                required
                value={w.start}
                onChange={(e) => change(i, { start: e.target.value })}
              />
              <span>to</span>
              <input
                aria-label="Window end"
                type="time"
                required
                value={w.end}
                onChange={(e) => change(i, { end: e.target.value })}
              />
              <button
                type="button"
                className="icon-btn"
                aria-label="Remove window"
                onClick={() => setWindows((rows) => rows.filter((_, j) => j !== i))}
              >
                <X size={16} />
              </button>
            </div>
          ))}
        </div>
        <button
          type="button"
          className="text-button"
          onClick={() => setWindows((w) => [...w, { day: 0, start: '07:00', end: '09:00' }])}
        >
          <Plus size={15} /> Add window
        </button>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="secondary" onClick={onClose}>
            Cancel
          </button>
          <button disabled={working} className="primary">
            Save settings
          </button>
        </div>
      </form>
    </Overlay>
  );
}

export function PlanView({
  data,
  onSettings,
  onComplete,
  onMove,
  onResolve,
  onReplay,
}: {
  data: Workspace;
  onSettings: () => void;
  onComplete: (id: string) => void;
  onMove: (w: Workout) => void;
  onResolve: (p: Proposal, a: 'apply' | 'dismiss') => Promise<void>;
  onReplay: () => void;
}) {
  const p = data.plan;
  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <div className="kicker">
            <Flag size={14} /> Marathon
          </div>
          <h1>Training plan</h1>
          <p>
            Race day {dayLabel(p.race_date, { day: 'numeric', month: 'long', year: 'numeric' })} · Target{' '}
            {p.target_pace}/km
          </p>
        </div>
        <button className="secondary" onClick={onSettings}>
          <SlidersHorizontal size={15} /> Settings
        </button>
      </div>
      <div className="section-title">
        <h2>Next seven days</h2>
        <a className="text-button" href={'/api/calendar.ics?profile=' + data.profile.id} download>
          <Download size={15} /> Export calendar
        </a>
      </div>
      <section className="result-card">
        <Workouts items={p.workouts} onComplete={onComplete} onMove={onMove} />
      </section>
      {data.pending.map((item) => (
        <ChangeCard key={item.id} p={item} onResolve={onResolve} />
      ))}
      <div className="section-title">
        <h2>Race progression</h2>
        <span>16 weeks</span>
      </div>
      <div className="phase-grid">
        {['Base', 'Build', 'Race specific', 'Taper'].map((phase) => {
          const parts = p.overview.filter((w) => w.phase === phase);
          return (
            <div key={phase}>
              <small>
                Weeks {parts[0].week}–{parts[parts.length - 1].week}
              </small>
              <h3>{phase}</h3>
              <p>
                {parts[0].km}–{Math.max(...parts.map((x) => x.km))} km/week
              </p>
            </div>
          );
        })}
      </div>
      <details className="weekly-detail">
        <summary>
          Weekly distance targets <ChevronRight size={15} />
        </summary>
        <div>
          {p.overview.map((w) => (
            <p key={w.week}>
              <span>
                Week {w.week} · {dayLabel(w.start)}
              </span>
              <strong>{w.km} km</strong>
            </p>
          ))}
        </div>
      </details>
      {data.profile.id === 'demo' && (
        <button className="secondary replay-action" onClick={onReplay}>
          <CalendarDays size={16} /> Try the recorded heat scenario
        </button>
      )}
    </div>
  );
}

export function ActivitiesView({
  data,
  onImport,
  onSource,
}: {
  data: Workspace;
  onImport: () => void;
  onSource: (s: Source) => void;
}) {
  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <div className="kicker">
            <Activity size={14} /> Running log
          </div>
          <h1>Activities</h1>
          <p>
            {data.profile.id === 'demo'
              ? 'Eight weeks from a public marathon training log.'
              : 'Your imported running history.'}
          </p>
        </div>
        <button className="primary" onClick={onImport}>
          <Upload size={15} /> Import runs
        </button>
      </div>
      <section className="result-card">
        <MetricStrip stats={data.plan.stats} />
      </section>
      {data.profile.id === 'demo' && (
        <button
          className="source-note"
          onClick={() =>
            onSource({
              id: 'dataset',
              kind: 'Activities',
              title: data.demo_source.title,
              section: 'Stat2Data · 2005',
              excerpt: data.demo_source.changes,
              url: data.demo_source.url,
              attribution: data.demo_source.attribution,
            })
          }
        >
          <BookOpen size={16} /> About the sample and original dates <ChevronRight size={15} />
        </button>
      )}
      <div className="section-title">
        <h2>Running history</h2>
        <span>{data.activities.length} runs</span>
      </div>
      {data.activities.length ? (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Distance</th>
                <th>Time</th>
                <th>Pace</th>
                {data.profile.id === 'demo' && <th>Original date</th>}
              </tr>
            </thead>
            <tbody>
              {data.activities.map((r) => {
                const sec = Math.round((r.duration_min * 60) / r.distance_km);
                return (
                  <tr key={r.id}>
                    <td>{dayLabel(r.date)}</td>
                    <td>{r.distance_km.toFixed(2)} km</td>
                    <td>{duration(r.duration_min)}</td>
                    <td>
                      {Math.floor(sec / 60)}:{String(sec % 60).padStart(2, '0')}/km
                    </td>
                    {data.profile.id === 'demo' && <td>{r.original_date}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="empty-state">
          <Upload />
          <h3>Bring in your first run</h3>
          <p>Choose a timestamped GPX or a CSV with date, distance_km and duration_min.</p>
          <button className="secondary" onClick={onImport}>
            Choose file
          </button>
        </div>
      )}
    </div>
  );
}

export function RoutesView({ data }: { data: Workspace }) {
  const [target, setTarget] = useState(8);
  const routes = data.routes
    .map((r) => {
      const laps = Math.max(1, Math.round(target / r.distance_km));
      return { ...r, laps, total_km: Number((laps * r.distance_km).toFixed(2)) };
    })
    .sort((a, b) => Math.abs(a.total_km - target) - Math.abs(b.total_km - target));
  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <div className="kicker">
            <MapPin size={14} /> {data.profile.city_name}, Spain
          </div>
          <h1>Running routes</h1>
          <p>Mapped running routes matched to your target distance.</p>
        </div>
      </div>
      <label className="distance-input">
        Target distance{' '}
        <input
          type="number"
          min="1"
          max="100"
          step=".5"
          value={target}
          onChange={(e) => setTarget(Math.max(1, Math.min(100, Number(e.target.value))))}
        />{' '}
        km
      </label>
      <RouteCard key={routes[0].id} routes={routes} />
    </div>
  );
}

export function SourcesView({ data, onSource }: { data: Workspace; onSource: (s: Source) => void }) {
  return (
    <div className="page">
      <div className="page-heading">
        <div>
          <div className="kicker">
            <BookOpen size={14} /> Knowledge base
          </div>
          <h1>Training research</h1>
          <p>Read the passages RunPilot uses to explain its coaching decisions.</p>
        </div>
      </div>
      <div className="papers">
        {data.sources.map((s) => (
          <button key={s.id} onClick={() => onSource(s)}>
            <BookOpen size={18} />
            <span>
              <b>{s.title}</b>
              <small>{s.section}</small>
            </span>
            <ChevronRight size={16} />
          </button>
        ))}
      </div>
    </div>
  );
}
