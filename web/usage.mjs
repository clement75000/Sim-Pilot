// What Claude used: tokens, estimated cost, and how full the plan's limits are.
import { html, useEffect, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
import { Num } from './parts.mjs';
import { title } from './words.mjs';

const state = { data: null, listeners: new Set() };
const tell = (d) => { state.data = d; for (const f of state.listeners) f(d); };
export const refresh = () => call('GET', 'usage').then(tell, () => {});
export function useUsage() {
  const [d, set] = useState(state.data);
  useEffect(() => { state.listeners.add(set); if (state.data) set(state.data); else refresh(); return () => state.listeners.delete(set); }, []);
  return d;
}
const NAMES = {
  invent: 'Invent', film: 'Film', review: 'Review', cut: 'Cut', music: 'Music', finish: 'Finish', ask: 'Requests in your words',
  concepts: 'Flight concepts', story: 'Story ideas', sharpen: 'Sharper story', scene: 'Light and weather', route: 'Route ideas', shots: 'Shot plans', shot: 'Ideas for a shot', fix: 'Fixes', critic: 'Critic',
};
/** claude-opus-5-5 → Opus 5.5; anything else as it is. */
const modelName = (id) => { const m = /^claude-([a-z]+)-(\d+)-(\d+)/.exec(id); return m ? `${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}.${m[3]}` : id; };
export const MODEL_NAMES = { '': 'Claude Code default', fable: 'Fable', opus: 'Opus', sonnet: 'Sonnet', haiku: 'Haiku' };
const all = (t) => t.in + t.out + t.read + t.write;
export const money = (n) => (n > 0 && n < 0.01 ? 'under $0.01' : `$${n.toFixed(2)}`);
export const tokens = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)} M` : n >= 1e3 ? `${Math.round(n / 1e3)} k` : String(n));
export const usedText = (u) => (u.cost === null ? `${tokens(all(u.tokens))} tokens so far` : `${money(u.cost)}, ${tokens(all(u.tokens))} tokens`);
const sum = (rows) => ({ n: rows.length, known: !rows.length || rows.some((r) => r.cost !== null), cost: rows.reduce((a, r) => a + (r.cost ?? 0), 0), tokens: rows.reduce((a, r) => { for (const k in a) a[k] += r.tokens[k]; return a; }, { in: 0, out: 0, read: 0, write: 0 }) });

/** What a step usually costs, from the last times it ran here. */
export function Usual({ step }) {
  const cost = useUsage()?.usual[step];
  return cost === undefined ? null : html`<span class="small soft usual">usually ${money(cost)}</span>`;
}

const LIMITS = { five_hour: '5-hour limit', seven_day: 'Weekly limit', seven_day_opus: 'Weekly Opus limit', seven_day_sonnet: 'Weekly Sonnet limit', overage: 'Extra usage' };
const share = (l) => (typeof l.used === 'number' ? Math.round(l.used <= 1 ? l.used * 100 : l.used) : null);
const current = (d) => (d?.limits ?? []).filter((l) => !l.resets || l.resets * 1000 > Date.now());

/** The meter in the header: this flight, and the fullest limit. */
export function Meter({ run }) {
  const d = useUsage();
  if (!d) return null;
  const s = sum(run ? d.rows.filter((r) => r.run === run) : d.rows.filter((r) => r.at * 1000 > new Date().setHours(0, 0, 0, 0)));
  const top = current(d).filter((l) => share(l) !== null).sort((a, b) => share(b) - share(a))[0], blocked = current(d).some((l) => l.status === 'rejected');
  return html`<a class="button meter" href="#usage"><span>${run ? 'This flight' : 'Today'} <b>${money(s.cost)}</b>, ${tokens(all(s.tokens))} tokens</span>
    ${blocked ? html`<span class="bad">limit reached</span>` : top && html`<span>${LIMITS[top.kind] ?? 'Limit'} ${share(top)}%</span>`}</a>`;
}

const when = (s) => new Date(s * 1000).toLocaleString('en', { weekday: 'short', hour: '2-digit', minute: '2-digit', hour12: false });

export function Usage() {
  const d = useUsage(), [why, setWhy] = useState('');
  useEffect(() => { document.title = 'Usage, Sim Pilot'; refresh(); const t = setInterval(refresh, 5000); return () => clearInterval(t); }, []);
  if (!d) return html`<p class="loading">Adding it up</p>`;
  const day = new Date().setHours(0, 0, 0, 0) / 1000, week = Date.now() / 1000 - 7 * 86400;
  const save = (change) => call('PUT', 'usage', change).then((x) => { setWhy(''); tell(x); }, (e) => setWhy(e.message));
  const group = (key) => Object.entries(Object.groupBy(d.rows, key)).map(([k, rows]) => [k, sum(rows)]).sort((a, b) => b[1].cost - a[1].cost);
  const models = {};
  for (const r of d.rows) for (const [m, v] of Object.entries(r.models)) { const x = (models[m] ??= { n: 0, cost: 0, tokens: { in: 0, out: 0, read: 0, write: 0 } }); x.n++; x.cost += v.cost; for (const k in x.tokens) x.tokens[k] += v[k]; }
  const table = (name, rows, label) => rows.length > 0 && html`<section class="panel tablecard"><h2>${name}</h2><div class="scroll" tabindex="0" role="region" aria-label=${name}><table><thead><tr><th></th><th>Requests</th><th>Cost</th><th>New input</th><th>From cache</th><th>Output</th></tr></thead>
    <tbody>${rows.map(([k, s]) => html`<tr><th scope="row">${label(k)}</th><td>${s.n}</td><td><b>${s.known === false ? 'not known' : money(s.cost)}</b></td><td>${tokens(s.tokens.in + s.tokens.write)}</td><td>${tokens(s.tokens.read)}</td><td>${tokens(s.tokens.out)}</td></tr>`)}</tbody></table></div></section>`;
  const limits = current(d), extra = limits.some((l) => l.extra), open = d.rows.filter((r) => r.cost === null).length;
  const picks = (k) => html`<select value=${d.prefs[k]} onChange=${(e) => save({ [k]: e.target.value })}>${d.models.map((m) => html`<option value=${m} selected=${m === d.prefs[k]}>${MODEL_NAMES[m]}</option>`)}</select>`;
  const ask = (k) => html`<div class="stack"><h3>${k === 'quick' ? 'Ideas' : 'Steps'}</h3><p class="small soft">${k === 'quick' ? 'Small requests: concepts, stories, routes, shots, fixes, critic.' : 'The skill at work: it invents, films, reviews, cuts and scores.'}</p>
    <label class="f"><span>Model</span>${picks(k)}</label>
    <${Num} label="Most one may cost, $" value=${d.prefs[k === 'quick' ? 'quick_cap' : 'cap'] ?? undefined} min=${0.05} max=${1000} step=${k === 'quick' ? '0.05' : '0.5'} empty placeholder="no limit" set=${(v) => save({ [k === 'quick' ? 'quick_cap' : 'cap']: v ?? null })} />
    ${k === 'model' && html`<p class="small soft">Applies to Invent, Cut and Music. Filming, reviewing and finishing are never cut off, because the aircraft could be flying.</p>`}</div>`;
  return html`<div class="sheet"><header class="top"><a class="button" href="#/">Flights</a><h1>Usage</h1></header><div class="page usage">
    ${why && html`<p class="bad" role="alert">${why}</p>`}
    <section class="totals" aria-label="Spent">${[['Today', day], ['Last 7 days', week], ['Everything', 0]].map(([n, from]) => { const s = sum(d.rows.filter((r) => r.at >= from)); return html`<div class="panel stat"><h2>${n}</h2><p class="big">${money(s.cost)}</p><p class="small soft">${tokens(all(s.tokens))} tokens in ${s.n} request${s.n === 1 ? '' : 's'}</p></div>`; })}</section>
    <p class="small soft note">Costs are Claude Code's own estimate at API prices, not a bill. With a Claude subscription, requests count against your plan's limits instead. With an API key, this is about what you pay.${open > 0 && ` ${open} request${open === 1 ? '' : 's'} still running or stopped early: only tokens are known for ${open === 1 ? 'it' : 'them'}.`}</p>
    <div class="pair">
    <section class="panel stack"><h2>Your plan's limits</h2>
      ${extra && html`<p class="bad"><b>You are on extra usage now, which is billed on top of your plan.</b></p>`}
      ${!limits.length ? html`<p class="soft">Known after the next request. Claude Code reports them for subscriptions only.</p>` : limits.map((l) => { const p = share(l); return html`<div class="limit"><div class="head"><h3>${LIMITS[l.kind] ?? title(l.kind)}</h3><span class=${`small ${l.status === 'rejected' ? 'bad' : 'soft'}`}>${l.status === 'rejected' ? 'Reached' : p === null ? 'Not near the limit' : html`<b class=${p >= 90 ? 'bad' : ''}>${p}% used</b>`}${l.resets ? `, starts again ${when(l.resets)}` : ''}</span></div>
        ${p !== null && html`<svg class="bar" viewBox="0 0 100 4" preserveAspectRatio="none" role="img" aria-label=${`${p}% used`}><rect width="100" height="4" rx="2" fill="var(--line)" /><rect width=${Math.min(100, p)} height="4" rx="2" fill=${p >= 90 ? 'var(--bad)' : 'var(--mag)'} /></svg>`}</div>`; })}
      ${limits.length > 0 && html`<p class="small soft">As of ${when(Math.max(...limits.map((l) => l.at)))}. Use outside this app counts too, and shows after the next request here.</p>`}</section>
    <section class="panel stack"><h2>Spend less, or more</h2><div class="grid2 choices">${ask('quick')}${ask('model')}</div></section>
    </div>
    ${table('By step', group((r) => r.step), (k) => NAMES[k] ?? k)}
    <div class="pair">
    ${table('By flight', group((r) => r.run || ''), (k) => (k ? html`<a href=${`#/${encodeURIComponent(k)}`}>${title(k.replace(/^\d{4}-\d\d-\d\d-/, ''))}</a>` : 'Before a flight was chosen'))}
    ${table('By model', Object.entries(models).sort((a, b) => b[1].cost - a[1].cost), modelName)}
    </div>
  </div></div>`;
}
