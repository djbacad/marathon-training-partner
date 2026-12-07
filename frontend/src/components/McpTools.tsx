import { ArrowUpRight, BookOpen, ExternalLink, Mountain, Sunrise } from 'lucide-react';
import type { Action, Workspace } from '../types';

export function McpTools({
  data,
  onAsk,
  disabled,
}: {
  data: Workspace;
  onAsk: (text: string, action: Action) => void;
  disabled: boolean;
}) {
  const city = data.profile.city_name;
  const examples = {
    daylight: {
      icon: Sunrise,
      label: 'Check daylight',
      action: 'daylight',
      description: 'Check whether your full run fits between local sunrise and sunset.',
      prompt: 'Can I run for 60 minutes in ' + city + ' tomorrow at 16:30 and finish before sunset?',
    },
    elevation: {
      icon: Mountain,
      label: 'Compare routes',
      action: 'route',
      description: 'Sample the terrain along mapped paths to compare their estimated climb.',
      prompt: 'Compare two routes near 5 km in ' + city + '. Which has less ascent per kilometre?',
    },
    pubmed: {
      icon: BookOpen,
      label: 'Find research',
      action: 'research',
      description: 'Search the running literature and open the indexed abstracts behind the answer.',
      prompt: 'Find PubMed research on tapering before a marathon for recreational runners.',
    },
  } as const;
  const combined =
    'Find a flat 5 km route in ' +
    city +
    ' for a 45-minute run tomorrow at 16:30. Will I finish before sunset? Find PubMed research on marathon tapering.';
  return (
    <div className="page mcp-page">
      <div className="page-heading">
        <div>
          <h1>MCP tools</h1>
          <p>
            RunPilot calls these public servers over the Model Context Protocol. Try a question, then expand
            Tools used in the answer to inspect each call.
          </p>
        </div>
      </div>
      {data.remote_mcp.length === 0 ? (
        <p className="notice-inline">Restart the RunPilot backend to load the public MCP integrations.</p>
      ) : (
        <section className="mcp-demo">
          <div>
            <h2>A run in {city}</h2>
            <p>Compare a 5 km route, check tomorrow’s daylight and find research on marathon tapering.</p>
          </div>
          <button className="primary" disabled={disabled} onClick={() => onAsk(combined, 'route')}>
            Try all three <ArrowUpRight size={16} />
          </button>
        </section>
      )}
      <div className="mcp-servers">
        {data.remote_mcp.map((s) => {
          const e = examples[s.id],
            Icon = e.icon;
          return (
            <section key={s.id} className="mcp-server">
              <div className="mcp-server-head">
                <Icon size={20} />
                <h2>{s.name}</h2>
              </div>
              <p>{e.description}</p>
              <details>
                <summary>Connection details</summary>
                <p>Streamable HTTP</p>
                <code>{s.endpoint}</code>
                <ul>
                  {s.methods.map((m) => (
                    <li key={m}>
                      <code>{m}</code>
                    </li>
                  ))}
                </ul>
                <a className="source-link" target="_blank" rel="noreferrer" href={s.docs}>
                  Server documentation <ExternalLink size={13} />
                </a>
              </details>
              <button className="secondary" disabled={disabled} onClick={() => onAsk(e.prompt, e.action)}>
                {e.label} <ArrowUpRight size={14} />
              </button>
            </section>
          );
        })}
      </div>
    </div>
  );
}
