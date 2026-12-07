import type { PromptBarModel } from './components/PromptBar';

export type ProfileId = 'demo' | 'personal';
export type View = 'coach' | 'plan' | 'activities' | 'routes' | 'sources' | 'mcp';
export type Action =
  | 'auto'
  | 'plan'
  | 'analysis'
  | 'replan'
  | 'route'
  | 'research'
  | 'weather'
  | 'daylight'
  | 'summary'
  | 'replay';
export interface WindowSlot {
  day: number;
  start: string;
  end: string;
}
export interface Profile {
  id: ProfileId;
  name: string;
  city: string;
  city_name: string;
  race_date: string;
  goal_minutes: number;
  availability: WindowSlot[];
}
export interface Stats {
  runs: number;
  distance_km: number;
  duration_min: number;
  longest_km: number;
  avg_pace: string;
  weekly_km: number[];
  weekly_average: number;
  start: string;
  end: string;
}
export interface Workout {
  id: string;
  date: string;
  start: string;
  kind: string;
  purpose: string;
  distance_km: number;
  duration_min: number;
  completed: boolean;
  revision: number;
}
export interface Plan {
  week: number;
  race_date: string;
  target_pace: string;
  goal_minutes: number;
  overview: { week: number; start: string; km: number; phase: string }[];
  workouts: Workout[];
}
export interface Route {
  id: string;
  city_name?: string;
  name: string;
  description: string;
  distance_km: number;
  total_km: number;
  laps: number;
  source_url: string;
  attribution: string;
  coordinates: [number, number][];
  terrain?: {
    ascent_m: number;
    ascent_per_km: number;
    samples: number;
    missing: number;
    attribution: string;
  };
}
export interface Daylight {
  city: string;
  date: string;
  timezone: string;
  sunrise: string;
  sunset: string;
  start: string | null;
  duration_min: number | null;
  finish: string | null;
  fits: boolean | null;
  verdict: string;
}
export interface Reading {
  time: string;
  temperature_c: number | null;
  precipitation_mm: number | null;
  wind_kph: number | null;
  aqi?: number | null;
}
export interface Weather {
  city_name?: string;
  at: string;
  replay: boolean;
  stale: boolean;
  checks: { date: string; start: string; workout: string; reading: Reading | null }[];
}
export interface Proposal {
  id: string;
  city_name?: string;
  recorded_at?: string | null;
  status: string;
  before: Workout;
  after: Workout;
  reason: string;
  replay: boolean;
  before_weather: Reading | null;
  after_weather: Reading | null;
  source_url?: string;
  daylight?: { sunrise: string; sunset: string };
}
export interface Source {
  id: string;
  ref?: number;
  kind: string;
  title: string;
  section: string;
  excerpt: string;
  context?: string;
  url?: string;
  attribution?: string;
  file_id?: string;
}
export interface Activity {
  id: string;
  date: string;
  original_date: string | null;
  distance_km: number;
  duration_min: number;
  source: string;
}
export interface Tool {
  id: string;
  name: string;
  summary: string;
  state: string;
  elapsed_ms: number;
  result: string;
  mcp?: {
    scope: 'remote' | 'local';
    transport: string;
    server: string;
    method: string;
    endpoint?: string;
    inputs: Record<string, string | number | boolean | string[]>;
  };
}
export interface Thread {
  id: string;
  title: string;
  updated_at: string;
}
export interface Message {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  detail: {
    status?: string;
    sources?: Source[];
    tools?: Tool[];
    notices?: string[];
    cards?: {
      plan?: Plan;
      stats?: Stats;
      weather?: Weather;
      daylight?: Daylight;
      routes?: Route[];
      proposal?: Proposal;
    };
    attachments?: { id: string; name: string }[];
  };
}
export interface Workspace {
  profile: Profile;
  cities: { id: string; name: string }[];
  remote_mcp: {
    id: 'daylight' | 'elevation' | 'pubmed';
    name: string;
    endpoint: string;
    docs: string;
    methods: string[];
  }[];
  models: PromptBarModel[];
  threads: Thread[];
  plan: Plan & { stats: Stats };
  pending: Proposal[];
  activities: Activity[];
  today: string;
  sources: Source[];
  routes: Route[];
  providers: Record<string, string>;
  server_dictation: boolean;
  demo_source: { title: string; url: string; attribution: string; changes: string };
}
export const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
export const dayLabel = (
  value: string,
  options: Intl.DateTimeFormatOptions = { weekday: 'short', day: 'numeric', month: 'short' },
) =>
  new Intl.DateTimeFormat('en-GB', { ...options, timeZone: 'UTC' }).format(
    new Date(value.slice(0, 10) + 'T12:00:00Z'),
  );
export function duration(minutes: number) {
  const n = Math.round(minutes);
  return n >= 60 ? Math.floor(n / 60) + 'h ' + (n % 60) + 'm' : n + ' min';
}
export function errorText(error: unknown) {
  return error instanceof Error ? error.message : 'Something went wrong.';
}
export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch('/api/' + path, options);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(
      typeof body.detail === 'string'
        ? body.detail
        : 'The request could not be completed (' + res.status + ').',
    );
  }
  return res.json();
}
