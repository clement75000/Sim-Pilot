// What Claude used: tokens, estimated cost, and how full the plan's limits are.
import { html, useEffect, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';

const state = { data: null, listeners: new Set() };
export const tell = (d) => { state.data = d; for (const f of state.listeners) f(d); };
export const refresh = () => call('GET', 'usage').then(tell, () => {});
export function useUsage() {
  const [d, set] = useState(state.data);
  useEffect(() => { state.listeners.add(set); if (state.data) set(state.data); else refresh(); return () => state.listeners.delete(set); }, []);
  return d;
}
export const NAMES = {
  invent: 'Invent', film: 'Film', review: 'Review', cut: 'Cut', music: 'Music', finish: 'Finish', ask: 'Requests in your words',
  concepts: 'Flight concepts', story: 'Story ideas', sharpen: 'Sharper story', scene: 'Light and weather', route: 'Route ideas', shots: 'Shot plans', shot: 'Ideas for a shot', take: 'New camera moves', fix: 'Fixes', critic: 'Critic',
};
/** claude-opus-5-5 → Opus 5.5; anything else as it is. */
export const modelName = (id) => { const m = /^claude-([a-z]+)-(\d+)-(\d+)/.exec(id); return m ? `${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}.${m[3]}` : id; };
export const MODEL_NAMES = { '': 'Claude Code default', fable: 'Fable', opus: 'Opus', sonnet: 'Sonnet', haiku: 'Haiku' };
export const all = (t) => t.in + t.out + t.read + t.write;
export const money = (n) => (n > 0 && n < 0.01 ? 'under $0.01' : `$${n.toFixed(2)}`);
export const tokens = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)} M` : n >= 1e3 ? `${Math.round(n / 1e3)} k` : String(n));
export const usedText = (u) => (u.cost === null ? `${tokens(all(u.tokens))} tokens so far` : `${money(u.cost)}, ${tokens(all(u.tokens))} tokens`);
export const sum = (rows) => ({ n: rows.length, known: !rows.length || rows.some((r) => r.cost !== null), cost: rows.reduce((a, r) => a + (r.cost ?? 0), 0), tokens: rows.reduce((a, r) => { for (const k in a) a[k] += r.tokens[k]; return a; }, { in: 0, out: 0, read: 0, write: 0 }) });

/** What a step usually costs, from the last times it ran here. */
export function Usual({ step }) {
  const cost = useUsage()?.usual[step];
  return cost === undefined ? null : html`<span class="small soft usual">usually ${money(cost)}</span>`;
}

export const LIMITS = { five_hour: '5-hour limit', seven_day: 'Weekly limit', seven_day_opus: 'Weekly Opus limit', seven_day_sonnet: 'Weekly Sonnet limit', overage: 'Extra usage' };
export const share = (l) => (typeof l.used === 'number' ? Math.round(l.used <= 1 ? l.used * 100 : l.used) : null);
export const current = (d) => (d?.limits ?? []).filter((l) => !l.resets || l.resets * 1000 > Date.now());

/** The meter in the header: this flight, and the fullest limit. */
export function Meter({ run }) {
  const d = useUsage();
  if (!d) return null;
  const s = sum(run ? d.rows.filter((r) => r.run === run) : d.rows.filter((r) => r.at * 1000 > new Date().setHours(0, 0, 0, 0)));
  const top = current(d).filter((l) => share(l) !== null).sort((a, b) => share(b) - share(a))[0], blocked = current(d).some((l) => l.status === 'rejected');
  return html`<a class="button meter" href="#usage"><span>${run ? 'This flight' : 'Today'} <b>${money(s.cost)}</b>, ${tokens(all(s.tokens))} tokens</span>
    ${blocked ? html`<span class="bad">limit reached</span>` : top && html`<span>${LIMITS[top.kind] ?? 'Limit'} ${share(top)}%</span>`}</a>`;
}

export const when = (s) => new Date(s * 1000).toLocaleString('en', { weekday: 'short', hour: '2-digit', minute: '2-digit', hour12: false });
