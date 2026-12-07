import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  AudioLines,
  BookOpen,
  CalendarDays,
  Check,
  ChevronDown,
  ChevronRight,
  Flag,
  FlaskConical,
  MapPin,
  Menu,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Plug,
  Route as RouteIcon,
  Settings2,
  SquarePen,
  UserRound,
  X,
} from 'lucide-react';
import { Attachment01Icon, Globe02Icon } from '@hugeicons/core-free-icons';
import PromptBar, { type PromptBarSendDetail } from './components/PromptBar';
import { Mark, MetricStrip } from './components/Visuals';
import { ChatMessage } from './components/Results';
import { McpTools } from './components/McpTools';
import {
  ActivitiesView,
  Overlay,
  PlanView,
  RoutesView,
  Settings,
  SourceDrawer,
  SourcesView,
} from './components/WorkspaceViews';
import { chooseFiles, dictate } from './input';
import {
  api,
  errorText,
  type Action,
  type Message,
  type ProfileId,
  type Proposal,
  type Source,
  type Thread,
  type Tool,
  type View,
  type Workspace,
} from './types';
import './styles.css';

const TABS = [
  { id: 'coach', label: 'Running coach', icon: AudioLines },
  { id: 'plan', label: 'Training plan', icon: CalendarDays },
  { id: 'activities', label: 'Activities', icon: Activity },
  { id: 'routes', label: 'Routes', icon: RouteIcon },
  { id: 'sources', label: 'Research library', icon: BookOpen },
  { id: 'mcp', label: 'MCP tools', icon: Plug },
] as const;
const suggestionsFor = (city: string) =>
  [
    {
      action: 'plan',
      title: 'Build a training plan',
      description: 'Work toward a sub-4 marathon',
      icon: Flag,
      prompt:
        'I want to run a sub-four-hour marathon. Analyze my recent performance, create a training plan, find suitable running routes and adjust my sessions according to the weather.',
    },
    {
      action: 'analysis',
      title: 'Analyze my runs',
      description: 'Explore pace and training load',
      icon: Activity,
      prompt: 'Analyze my recent running performance. How are my weekly distance and average pace trending?',
    },
    {
      action: 'route',
      title: 'Find a route',
      description: 'Find a running circuit in ' + city,
      icon: RouteIcon,
      prompt: 'Find an 8 km running route in ' + city + '.',
    },
  ] as const;
const SOURCES = [
  {
    key: 'files',
    name: 'Photos & files',
    description: 'Upload from this device',
    icon: Attachment01Icon,
    attach: true,
  },
  { key: 'web', name: 'Web search', description: 'Live results', icon: Globe02Icon },
];
const COMMANDS = [{ key: 'summarize', name: '/summarize', description: 'Digest the thread so far' }];
const emptySend: PromptBarSendDetail = { attachments: [] };
type StreamEvent =
  | { type: 'start'; thread: Thread; user: Message; assistant: Message }
  | { type: 'text'; delta: string }
  | { type: 'tool'; tool: Tool }
  | { type: 'source'; source: Source }
  | { type: 'notice'; text: string }
  | { type: 'cards'; cards: NonNullable<Message['detail']['cards']> }
  | { type: 'end'; status: string };

function App() {
  const [runner, setRunner] = useState<ProfileId>(() =>
    localStorage.getItem('runpilot.runner') === 'personal' ? 'personal' : 'demo',
  );
  const [data, setData] = useState<Workspace | null>(null),
    [view, setView] = useState<View>('coach');
  const [messages, setMessages] = useState<Message[]>([]),
    [thread, setThread] = useState<string | null>(null);
  const [busy, setBusy] = useState(false),
    [loadingChat, setLoadingChat] = useState(false),
    [error, setError] = useState('');
  const [toast, setToast] = useState(''),
    [source, setSource] = useState<Source | null>(null),
    [settings, setSettings] = useState(false);
  const [collapsed, setCollapsed] = useState(false),
    [mobileOpen, setMobileOpen] = useState(false),
    [profileMenu, setProfileMenu] = useState(false);
  const [composerKey, setComposerKey] = useState(0);
  const [savingCity, setSavingCity] = useState(false);
  const workspaceRequest = useRef(0);
  const [lastModel, setLastModel] = useState<string>(),
    [lastEffort, setLastEffort] = useState('Low');
  const active = useRef<{ controller: AbortController; id?: string; threadId?: string } | null>(null);
  const loadId = useRef(0),
    scroll = useRef<HTMLDivElement>(null),
    stick = useRef(true);
  const profileRef = useRef(runner);
  profileRef.current = runner;
  const refresh = useCallback(async (profile: ProfileId) => {
    const request = ++workspaceRequest.current;
    const result = await api<Workspace>('workspace?profile=' + profile);
    if (profileRef.current === profile && workspaceRequest.current === request) {
      setData({
        ...result,
        profile: {
          ...result.profile,
          city: result.profile.city ?? 'madrid',
          city_name: result.profile.city_name ?? 'Madrid',
        },
        cities: result.cities ?? [{ id: 'madrid', name: 'Madrid' }],
        remote_mcp: result.remote_mcp ?? [],
      });
      setError('');
    }
  }, []);
  useEffect(() => {
    void refresh(runner).catch((e) => setError(errorText(e)));
  }, [runner, refresh]);
  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(''), 6500);
    return () => clearTimeout(id);
  }, [toast]);
  useEffect(() => {
    if (stick.current && scroll.current && view === 'coach')
      scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [messages, view]);
  useEffect(
    () => () => {
      active.current?.controller.abort();
    },
    [],
  );
  useEffect(() => {
    const fn = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMobileOpen(false);
        setProfileMenu(false);
      }
    };
    window.addEventListener('keydown', fn);
    return () => window.removeEventListener('keydown', fn);
  }, []);

  function navigate(v: View) {
    if (active.current) return;
    loadId.current++;
    setLoadingChat(false);
    setView(v);
    setMobileOpen(false);
    setProfileMenu(false);
    if (scroll.current) scroll.current.scrollTop = 0;
  }
  function newChat() {
    navigate('coach');
    if (active.current) return;
    setMessages([]);
    setThread(null);
    setComposerKey((k) => k + 1);
    stick.current = true;
  }
  function switchProfile(p: ProfileId) {
    if (active.current) return;
    newChat();
    setProfileMenu(false);
    setData(null);
    setRunner(p);
    profileRef.current = p;
    localStorage.setItem('runpilot.runner', p);
  }

  async function changeCity(city: string) {
    if (!data || savingCity || active.current || city === data.profile.city) return;
    setSavingCity(true);
    ++workspaceRequest.current;
    try {
      const workspace = await api<Workspace>('profile/' + runner + '/city', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ city }),
      });
      if (profileRef.current !== runner) return;
      ++workspaceRequest.current;
      setData(workspace);
      const pending = new Set(workspace.pending.map((p) => p.id));
      setMessages((items) =>
        items.map((m) => {
          const proposal = m.detail.cards?.proposal;
          if (proposal?.status !== 'pending' || pending.has(proposal.id)) return m;
          return {
            ...m,
            detail: {
              ...m.detail,
              cards: {
                ...m.detail.cards,
                proposal: { ...proposal, status: 'expired' },
              },
            },
          };
        }),
      );
    } catch (e) {
      setToast(errorText(e));
    } finally {
      setSavingCity(false);
    }
  }
  async function openThread(id: string) {
    if (active.current) return;
    navigate('coach');
    const seq = ++loadId.current;
    setLoadingChat(true);
    try {
      const response = await api<{ messages: Message[] }>('threads/' + id + '?profile=' + runner);
      if (seq === loadId.current) {
        setThread(id);
        setMessages(response.messages);
        setComposerKey((k) => k + 1);
        stick.current = true;
      }
    } catch (e) {
      setToast(errorText(e));
    } finally {
      if (seq === loadId.current) setLoadingChat(false);
    }
  }
  async function send(
    text: string,
    detail: PromptBarSendDetail = emptySend,
    action: Action = 'auto',
    sessionId?: string,
  ) {
    if (active.current || !data || loadingChat || savingCity) return;
    const model = detail.model || data.models.find((m) => m.key === lastModel) || data.models[0];
    const effort = detail.effort || (model?.efforts?.includes(lastEffort) ? lastEffort : model?.efforts?.[0]);
    if (model) setLastModel(model.key);
    if (effort) setLastEffort(effort);
    const fresh = view !== 'coach';
    const previous = fresh ? null : thread;
    const job: { controller: AbortController; id?: string; threadId?: string } = {
      controller: new AbortController(),
    };
    active.current = job;
    setBusy(true);
    setView('coach');
    setMobileOpen(false);
    setProfileMenu(false);
    stick.current = true;
    if (fresh) {
      setMessages([]);
      setThread(null);
    }
    const update = (fn: (m: Message) => Message) =>
      setMessages((rows) => rows.map((m) => (m.id === job.id ? fn(m) : m)));
    const onEvent = (e: StreamEvent) => {
      if (e.type === 'start') {
        job.id = e.assistant.id;
        job.threadId = e.thread.id;
        setThread(e.thread.id);
        setMessages((rows) => [...rows, e.user, e.assistant]);
        setData((d) =>
          d ? { ...d, threads: [e.thread, ...d.threads.filter((t) => t.id !== e.thread.id)] } : d,
        );
        return;
      }
      update((m) => {
        const d = m.detail;
        if (e.type === 'text') return { ...m, text: m.text + e.delta };
        if (e.type === 'tool')
          return {
            ...m,
            detail: { ...d, tools: [...(d.tools || []).filter((t) => t.id !== e.tool.id), e.tool] },
          };
        if (e.type === 'source') return { ...m, detail: { ...d, sources: [...(d.sources || []), e.source] } };
        if (e.type === 'cards') return { ...m, detail: { ...d, cards: { ...d.cards, ...e.cards } } };
        if (e.type === 'notice') return { ...m, detail: { ...d, notices: [...(d.notices || []), e.text] } };
        return { ...m, detail: { ...d, status: e.status } };
      });
    };
    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: job.controller.signal,
        body: JSON.stringify({
          profile: runner,
          thread_id: previous,
          text,
          action,
          session_id: sessionId,
          attachment_ids: detail.attachments,
          model: model?.key,
          effort,
        }),
      });
      if (!res.ok || !res.body) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(
          typeof detail.detail === 'string' ? detail.detail : 'Could not start the conversation.',
        );
      }
      const reader = res.body.getReader(),
        decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        let newline;
        while ((newline = buffer.indexOf('\n')) >= 0) {
          const line = buffer.slice(0, newline);
          buffer = buffer.slice(newline + 1);
          if (line) onEvent(JSON.parse(line));
        }
        if (done) break;
      }
    } catch (e) {
      if (job.controller.signal.aborted)
        update((m) => ({ ...m, detail: { ...m.detail, status: 'stopped' } }));
      else {
        setToast(errorText(e));
        update((m) => ({ ...m, detail: { ...m.detail, status: 'error' } }));
      }
    } finally {
      if (active.current === job) {
        active.current = null;
        setBusy(false);
        void refresh(runner).catch((e) => setToast(errorText(e)));
      }
    }
  }
  function stop() {
    const job = active.current;
    if (!job) return;
    if (job.id) {
      void api('turns/' + job.id + '/stop', { method: 'POST' }).catch(() => job.controller.abort());
    } else job.controller.abort();
  }
  async function attach() {
    try {
      const files = await chooseFiles('.png,.jpg,.jpeg,.webp,.pdf,.csv,.gpx,.md,.txt');
      if (files.length > 5) throw new Error('Choose up to five attachments per message.');
      return await Promise.all(
        files.map(async (file) => {
          const form = new FormData();
          form.append('file', file);
          const upload = await api<{ id: string; name: string }>('attachments?profile=' + runner, {
            method: 'POST',
            body: form,
          });
          return { key: upload.id, name: upload.name };
        }),
      );
    } catch (e) {
      setToast(errorText(e));
      return [];
    }
  }
  async function importRuns() {
    try {
      const files = await chooseFiles('.csv,.gpx');
      if (!files.length) return;
      const form = new FormData();
      files.forEach((f) => form.append('files', f));
      const result = await api<{ added: number; duplicates: number; proposal: Proposal | null }>(
        'activities/import',
        { method: 'POST', body: form },
      );
      if (runner !== 'personal') switchProfile('personal');
      setView(result.proposal ? 'plan' : 'activities');
      await refresh('personal');
      setToast(
        'Imported ' +
          result.added +
          ' run' +
          (result.added === 1 ? '' : 's') +
          (result.duplicates ? ' · ' + result.duplicates + ' already in your log' : '') +
          (result.proposal ? ' · A workout change is ready to review.' : ''),
      );
    } catch (e) {
      setToast(errorText(e));
    }
  }
  async function resolve(p: Proposal, action: 'apply' | 'dismiss') {
    try {
      const result = await api<{ status: string }>(
        'proposals/' + p.id + '/' + action + '?profile=' + runner,
        { method: 'POST' },
      );
      setMessages((rows) =>
        rows.map((m) =>
          m.detail.cards?.proposal?.id === p.id
            ? {
                ...m,
                detail: {
                  ...m.detail,
                  cards: { ...m.detail.cards, proposal: { ...p, status: result.status } },
                },
              }
            : m,
        ),
      );
      await refresh(runner);
      setToast(result.status === 'applied' ? 'Training calendar updated.' : 'Original workout kept.');
    } catch (e) {
      setToast(errorText(e));
    }
  }
  async function complete(id: string) {
    try {
      await api('workouts/' + id + '/complete?profile=' + runner, { method: 'POST' });
      await refresh(runner);
      setToast('Workout marked complete.');
    } catch (e) {
      setToast(errorText(e));
    }
  }
  const replay = () =>
    void send(
      'Use the recorded ' +
        data?.profile.city_name +
        ' heat scenario to compare my next workout with another available training window.',
      emptySend,
      'replay',
    );
  const composer = data && (
    <PromptBar
      key={composerKey}
      placeholder="Ask anything"
      sources={SOURCES}
      commands={COMMANDS}
      models={data.models}
      efforts={[]}
      defaultModel={lastModel}
      onModelChange={setLastModel}
      defaultEffort={lastEffort}
      onEffortChange={setLastEffort}
      busy={busy}
      onSend={(t, d) => void send(t, d)}
      onStop={stop}
      onAttach={attach}
      onDictate={async (signal) => {
        try {
          return await dictate(signal, data.server_dictation);
        } catch (e) {
          setToast(errorText(e));
          return '';
        }
      }}
      background="#27272a"
      color="#f5f5f5"
      menuBackground="#323236"
      sparkColor="#b39dff"
      sparkBoost={1}
      width={400}
      radius={16}
      maxRows={5}
      morphDuration={240}
      squash={0.12}
      tilt={8}
      pressScale={0.96}
    />
  );
  const atHome = view === 'coach' && !messages.length && !busy && !loadingChat;
  const goal = data?.profile.goal_minutes || 240;
  const goalLabel =
    (goal % 60 === 0 ? 'Sub-' + goal / 60 : Math.floor(goal / 60) + 'h ' + (goal % 60) + 'm') + ' marathon';
  return (
    <div className={'shell' + (collapsed ? ' collapsed' : '') + (mobileOpen ? ' mobile-open' : '')}>
      {mobileOpen && (
        <button
          className="mobile-backdrop"
          aria-label="Close navigation"
          onClick={() => setMobileOpen(false)}
        />
      )}
      <aside className="sidebar" inert={savingCity}>
        <header className="brand">
          <span className="brand-mark">
            <Mark size={31} />
          </span>
          <b>RunPilot</b>
          <button
            className="icon-btn side-collapse"
            aria-label="Collapse sidebar"
            onClick={() => {
              setCollapsed(true);
              setMobileOpen(false);
            }}
          >
            <PanelLeftClose size={17} />
          </button>
        </header>
        <button className="new-chat" disabled={busy} onClick={newChat}>
          <SquarePen size={17} /> New chat <Plus size={14} />
        </button>
        <div className="nav-caption">Workspace</div>
        <nav>
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              disabled={busy}
              aria-current={view === id ? 'page' : undefined}
              className={'nav-item' + (view === id ? ' active' : '')}
              key={id}
              onClick={() => navigate(id)}
            >
              <Icon size={17} />
              {label}
            </button>
          ))}
        </nav>
        <div className="nav-caption history-label">Recent chats</div>
        <div className="history">
          {data?.threads.length ? (
            data.threads.map((t) => (
              <button
                disabled={busy}
                key={t.id}
                title={t.title}
                className={thread === t.id && view === 'coach' ? 'chosen' : ''}
                onClick={() => void openThread(t.id)}
              >
                <MessageSquare size={14} />
                <span>{t.title}</span>
              </button>
            ))
          ) : (
            <small>No conversations yet</small>
          )}
        </div>
        <div className="sidebar-bottom">
          <button className="goal-mini" disabled={busy} onClick={() => setSettings(true)}>
            <span className="goal-icon">
              <Flag size={17} />
            </span>
            <span>
              <small>Race goal</small>
              <b>{goalLabel}</b>
            </span>
            <ChevronRight size={14} />
          </button>
          <button className="profile-button" disabled={busy} onClick={() => setProfileMenu(true)}>
            <span className="avatar">
              <UserRound size={17} />
            </span>
            <span>
              <b>{data?.profile.name || 'Runner'}</b>
              <small>Local workspace</small>
            </span>
            <ChevronDown size={14} />
          </button>
        </div>
      </aside>
      <main>
        <header className="topbar">
          <div className="top-left">
            <button
              className="icon-btn desktop-toggle"
              aria-label="Expand sidebar"
              onClick={() => setCollapsed(false)}
            >
              <PanelLeftOpen size={18} />
            </button>
            <button
              className="icon-btn mobile-toggle"
              aria-label="Open navigation"
              onClick={() => setMobileOpen(true)}
            >
              <Menu size={19} />
            </button>
            <span>{TABS.find((t) => t.id === view)?.label}</span>
          </div>
          {data && (
            <label className="location">
              <MapPin size={15} aria-hidden="true" />
              <select
                aria-label="Running city"
                value={data.profile.city}
                disabled={busy || savingCity}
                onChange={(e) => void changeCity(e.target.value)}
              >
                {data.cities.map((city) => (
                  <option key={city.id} value={city.id}>
                    {city.name}, ES
                  </option>
                ))}
              </select>
              <ChevronDown size={13} aria-hidden="true" />
            </label>
          )}
        </header>
        <div
          className={'main-scroll' + (atHome ? ' home-scroll' : '')}
          ref={scroll}
          inert={savingCity}
          aria-busy={savingCity}
          onScroll={(e) => {
            const el = e.currentTarget;
            stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 130;
          }}
        >
          {!data ? (
            <div className="boot">
              <Mark size={42} />
              <h2>{error ? 'Couldn’t load your workspace' : 'Opening your workspace…'}</h2>
              {error && (
                <>
                  <p>{error}</p>
                  <button
                    className="secondary"
                    onClick={() => void refresh(runner).catch((e) => setError(errorText(e)))}
                  >
                    Try again
                  </button>
                </>
              )}
            </div>
          ) : view === 'coach' ? (
            atHome ? (
              <div className="home">
                <div className="home-mark">
                  <Mark size={49} />
                </div>
                <h1>What are we training for?</h1>
                <p className="home-sub">
                  {data.plan.stats.runs
                    ? 'Your last ' + data.plan.stats.runs + ' runs are ready to explore.'
                    : 'Bring in your runs or ask about marathon training.'}
                </p>
                <div className="home-composer">{composer}</div>
                <div className="suggestions">
                  {suggestionsFor(data.profile.city_name).map((s) => (
                    <button
                      key={s.action}
                      aria-label={s.title}
                      onClick={() => void send(s.prompt, emptySend, s.action)}
                    >
                      <s.icon size={19} />
                      <strong>{s.title}</strong>
                      <span>{s.description}</span>
                    </button>
                  ))}
                </div>
                <section className="snapshot">
                  <header>
                    <div>
                      <Activity size={15} />
                      <h2>Training snapshot</h2>
                    </div>
                    <span>Last 8 weeks</span>
                  </header>
                  <MetricStrip stats={data.plan.stats} />
                </section>
              </div>
            ) : (
              <div className="conversation">
                {messages.map((m) => (
                  <ChatMessage
                    key={m.id}
                    m={m}
                    onSource={setSource}
                    onResolve={resolve}
                    onPlan={() => navigate('plan')}
                  />
                ))}
                {loadingChat && <p className="muted">Opening conversation…</p>}
                {busy && !messages.length && <p className="muted">Opening coaching session…</p>}
                {!busy && messages.some((m) => m.detail.cards?.plan) && data.profile.id === 'demo' && (
                  <button className="followup" onClick={replay}>
                    <FlaskConical size={15} /> Try the recorded heat scenario
                  </button>
                )}
              </div>
            )
          ) : view === 'plan' ? (
            <PlanView
              data={data}
              onSettings={() => setSettings(true)}
              onComplete={(id) => void complete(id)}
              onMove={(w) =>
                void send(
                  'Compare alternative training windows for my ' +
                    w.kind.toLowerCase() +
                    ' on ' +
                    w.date +
                    '. Move it to another available time.',
                  emptySend,
                  'replan',
                  w.id,
                )
              }
              onResolve={resolve}
              onReplay={replay}
            />
          ) : view === 'activities' ? (
            <ActivitiesView data={data} onImport={() => void importRuns()} onSource={setSource} />
          ) : view === 'routes' ? (
            <RoutesView data={data} />
          ) : view === 'mcp' ? (
            <McpTools
              data={data}
              disabled={busy || savingCity}
              onAsk={(text, action) => void send(text, emptySend, action)}
            />
          ) : (
            <SourcesView data={data} onSource={setSource} />
          )}
        </div>
        {data && view === 'coach' && !atHome && !loadingChat && (
          <div className="chat-dock" inert={savingCity}>
            {composer}
          </div>
        )}
      </main>
      {source && <SourceDrawer source={source} profile={runner} onClose={() => setSource(null)} />}
      {settings && data && (
        <Settings
          profile={data.profile}
          onClose={() => setSettings(false)}
          onSaved={(p) => {
            setSettings(false);
            void refresh(runner);
            setToast(p ? 'A change is ready for review in your training plan.' : 'Training settings saved.');
            if (p) setView('plan');
          }}
        />
      )}
      {profileMenu && data && (
        <Overlay title="Runner profile" onClose={() => setProfileMenu(false)}>
          <div className="profile-options">
            {(['demo', 'personal'] as const).map((p) => (
              <button key={p} onClick={() => (p === runner ? setProfileMenu(false) : switchProfile(p))}>
                <UserRound size={18} />
                <span>
                  <b>{p === 'demo' ? 'Demo runner' : 'My running log'}</b>
                  <small>
                    {p === 'demo'
                      ? 'Public marathon training history'
                      : 'Your imported CSV and GPX activities'}
                  </small>
                </span>
                {p === runner && <Check size={17} />}
              </button>
            ))}
            <button
              onClick={() => {
                setProfileMenu(false);
                setSettings(true);
              }}
            >
              <Settings2 size={18} />
              <span>Training settings</span>
              <ChevronRight size={16} />
            </button>
            <small className="provider-line">
              {data.providers.chat} · {data.providers.vectors} · {data.providers.files} storage
            </small>
          </div>
        </Overlay>
      )}
      {toast && (
        <div role="status" className="toast">
          {toast}
          <button className="icon-btn" onClick={() => setToast('')} aria-label="Dismiss notification">
            <X size={14} />
          </button>
        </div>
      )}
    </div>
  );
}
export default App;
