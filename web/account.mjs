// The pages about the app itself: what Claude used, and the settings.
import { html, useEffect, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
import { LAYERS } from './map.mjs';
import { Num } from './parts.mjs';
import { CopyField, Fold, Head, Icon, loadRuns, Segments, Shell, usePrefs, setPref, useRuns } from './shell.mjs';
import { all, current, LIMITS, MODEL_NAMES, modelName, money, NAMES, refresh, share, sum, tell, tokens, useUsage, when } from './usage.mjs';
import { title } from './words.mjs';

const Loading = ({ page, name, text }) => html`<${Shell} page=${page} crumbs=${[[name]]}><div class="page"><p class="soft">${text}</p></div><//>`;

export function Usage() {
  const d = useUsage();
  useEffect(() => { document.title = 'Usage, Sim Pilot'; refresh(); const t = setInterval(refresh, 5000); return () => clearInterval(t); }, []);
  if (!d) return html`<${Loading} page="usage" name="Usage" text="Adding it up" />`;
  const day = new Date().setHours(0, 0, 0, 0) / 1000, week = Date.now() / 1000 - 7 * 86400;
  const group = (key) => Object.entries(Object.groupBy(d.rows, key)).map(([k, rows]) => [k, sum(rows)]).sort((a, b) => b[1].cost - a[1].cost);
  const models = {};
  for (const r of d.rows) for (const [m, v] of Object.entries(r.models)) { const x = (models[m] ??= { n: 0, cost: 0, tokens: { in: 0, out: 0, read: 0, write: 0 } }); x.n++; x.cost += v.cost; for (const k in x.tokens) x.tokens[k] += v[k]; }
  const table = (name, icon, rows, label, open) => rows.length > 0 && html`<${Fold} name=${name} icon=${icon} open=${open} meta=${`${rows.length} row${rows.length === 1 ? '' : 's'}, ${money(rows.reduce((a, [, s]) => a + s.cost, 0))}`}>
    <div class="scroll" tabindex="0" role="region" aria-label=${name}><table><thead><tr><th></th><th>Requests</th><th>Cost</th><th>New input</th><th>From cache</th><th>Output</th></tr></thead>
    <tbody>${rows.map(([k, s]) => html`<tr><th scope="row">${label(k)}</th><td>${s.n}</td><td><b>${s.known === false ? 'not known' : money(s.cost)}</b></td><td>${tokens(s.tokens.in + s.tokens.write)}</td><td>${tokens(s.tokens.read)}</td><td>${tokens(s.tokens.out)}</td></tr>`)}</tbody></table></div><//>`;
  const limits = current(d), extra = limits.some((l) => l.extra), open = d.rows.filter((r) => r.cost === null).length;
  return html`<${Shell} page="usage" crumbs=${[['Usage']]} actions=${html`<a class="button" href="#settings"><${Icon} name="settings" /><span class="label">Models and limits</span></a>`} meter=${false}><div class="page usage">
    <section class="totals" aria-label="Spent">${[['Today', day, 'clock'], ['Last 7 days', week, 'date'], ['Everything', 0, 'usage']].map(([n, from, icon]) => { const s = sum(d.rows.filter((r) => r.at >= from)); return html`<div class="panel stat"><${Head} icon=${icon}>${n}<//><p class="big">${money(s.cost)}</p><p class="small soft">${tokens(all(s.tokens))} tokens in ${s.n} request${s.n === 1 ? '' : 's'}</p></div>`; })}</section>
    <p class="small soft note">Costs are Claude Code's own estimate at API prices, not a bill. With a Claude subscription, requests count against your plan's limits instead. With an API key, this is about what you pay.${open > 0 && ` ${open} request${open === 1 ? '' : 's'} still running or stopped early: only tokens are known for ${open === 1 ? 'it' : 'them'}.`}</p>
    <section class="panel stack"><${Head} icon="gauge">Your plan's limits<//>
      ${extra && html`<p class="bad withicon"><${Icon} name="alert" /><b>You are on extra usage now, which is billed on top of your plan.</b></p>`}
      ${!limits.length ? html`<p class="soft">Known after the next request. Claude Code reports them for subscriptions only.</p>` : html`<div class="limits">${limits.map((l) => { const p = share(l), hit = l.status === 'rejected' || p >= 90; return html`<div class="limit">
        <h3>${LIMITS[l.kind] ?? title(l.kind)}</h3>
        <svg class="bar" viewBox="0 0 100 4" preserveAspectRatio="none" role="img" aria-label=${p === null ? 'Not known' : `${p}% used`}><rect width="100" height="4" rx="2" fill="var(--line)" />${p !== null && html`<rect width=${Math.min(100, p)} height="4" rx="2" fill=${hit ? 'var(--bad)' : 'var(--mag)'} />`}</svg>
        <b class=${`pct ${hit ? 'bad' : ''}`}>${l.status === 'rejected' ? 'Reached' : p === null ? '–' : `${p}%`}</b>
        <span class="small soft" title=${l.resets ? `Starts again ${when(l.resets)}` : ''}>${l.resets ? `in ${until(l.resets)}` : ''}</span></div>`; })}</div>`}
      ${limits.length > 0 && html`<p class="small soft">As of ${when(Math.max(...limits.map((l) => l.at)))}. Use outside this app counts too, and shows after the next request here.</p>`}</section>
    ${table('By step', 'play', group((r) => r.step), (k) => NAMES[k] ?? k, true)}
    <div class="pair">
    ${table('By flight', 'flights', group((r) => r.run || ''), (k) => (k ? html`<a href=${`#/${encodeURIComponent(k)}`}>${title(k.replace(/^\d{4}-\d\d-\d\d-/, ''))}</a>` : 'Before a flight was chosen'), false)}
    ${table('By model', 'ai', Object.entries(models).sort((a, b) => b[1].cost - a[1].cost), modelName, false)}
    </div>
  </div><//>`;
}

/** How long until a time: 4h 23m, 5d 2h, 12m. */
const until = (t) => { const m = Math.max(1, Math.round((t - Date.now() / 1000) / 60)), h = Math.floor(m / 60), d = Math.floor(h / 24); return d ? `${d}d${h % 24 ? ` ${h % 24}h` : ''}` : h ? `${h}h ${m % 60}m` : `${m}m`; };
const ago = (t) => { const s = Date.now() / 1000 - t; return s < 90 ? 'just now' : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`; };
const clockAt = (t) => new Date(t * 1000).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });

/** Other devices on the local network: on or off, the address, the pairing code and the paired devices. On a paired device: forget it. */
function Devices() {
  const [v, setV] = useState(null), [why, setWhy] = useState(''), [busy, setBusy] = useState(false);
  const load = () => call('GET', 'lan').then((x) => { setV(x); }, (e) => setWhy(e.message));
  useEffect(() => { load(); const t = setInterval(load, 3000); return () => clearInterval(t); }, []);
  const send = async (method, body) => { setBusy(true); setWhy(''); try { setV(await call(method, 'lan', body)); } catch (e) { setWhy(e.message); } setBusy(false); };
  if (!v) return null;
  if (v.remote) {
    return html`<section class="panel"><${Head} icon="device">This device<//>
      <${Row} name=${v.device.name} help="Paired with the computer that runs Sim Pilot. Forget it to pair again, or when you give the device away.">
        <button type="button" disabled=${busy} onClick=${async () => { await call('POST', 'lan', { forget: true }).catch(() => {}); location.replace('/'); }}><${Icon} name="forget" />Forget this device</button><//></section>`;
  }
  const code = v.code, digits = code ? `${code.digits.slice(0, 3)} ${code.digits.slice(3)}` : '';
  return html`<section class="panel" id="devices"><${Head} icon="device">Other devices<//>
    ${why && html`<p class="bad" role="alert">${why}</p>`}
    <${Row} name="Use Sim Pilot from other devices" icon="power" help="A tablet or phone on the same network, such as one beside the simulator. Anyone you pair can do all you can here, Claude's steps included. Use it on a network you trust, such as your home: the connection is not encrypted.">
      <${Segments} label="Other devices" value=${v.on ? 'on' : 'off'} set=${(x) => send('PUT', { on: x === 'on' })} options=${[['off', 'Off', 'power'], ['on', 'On', 'link']]} /><//>
    ${v.on && v.error && html`<p class="bad">${v.error}</p>`}
    ${v.running && html`
      <${Row} name="Address" icon="link" help="Open it on the device. Windows may first ask whether Python may use the network: allow it for private networks.">${v.addresses.length ? html`<ul class="addresses">${v.addresses.map((a) => html`<li><${CopyField} text=${a} label=${`Copy ${a}`} /></li>`)}</ul>` : html`<p class="soft">This computer is on no network now.</p>`}<//>
      <${Row} name="Pairing code" icon="key" help=${code ? `For one device, until ${clockAt(code.until)}. After 5 wrong tries it stops working.` : 'Show a code, then type it on the device.'}>
        <div class="paircode">${code && html`<output class="digits" aria-label=${`Pairing code ${code.digits.split('').join(' ')}`}>${digits}</output>`}<button type="button" disabled=${busy} onClick=${() => send('POST', { code: true })}><${Icon} name=${code ? 'again' : 'key'} />${code ? 'New code' : 'Show a code'}</button></div><//>`}
    <${Row} name="Paired devices" icon="device" help=${v.devices.length ? 'Removing one closes it out at once; it can pair again with a new code.' : 'None yet.'}>
      ${v.devices.length > 0 && html`<ul class="devices">${v.devices.map((d) => html`<li key=${d.id}><${Icon} name="device" /><div><b>${d.name}</b><p class="small soft">${d.ip}, last seen ${ago(d.seen)}</p></div><button type="button" disabled=${busy} aria-label=${`Remove ${d.name}`} onClick=${() => send('POST', { remove: d.id })}><${Icon} name="trash" />Remove</button></li>`)}</ul>
        ${v.devices.length > 1 && html`<button type="button" class="quiet" disabled=${busy} onClick=${() => send('POST', { remove: 'all' })}><${Icon} name="trash" />Remove all</button>`}`}<//></section>`;
}

/** One setting: its name and help on the left, the control on the right; stacked on narrow screens. */
const Row = ({ name, icon, help, children }) => html`<div class="setting"><div><h3 class=${icon ? 'ih' : ''}>${icon && html`<${Icon} name=${icon} />`}<span>${name}</span></h3>${help && html`<p class="small soft">${help}</p>`}</div><div class="control">${children}</div></div>`;

/** Where the flights are saved. A paired device sees it; only the computer changes it. Until one is chosen, it asks. */
export function Folder({ data }) {
  const [text, setText] = useState(null), [why, setWhy] = useState(''), [busy, setBusy] = useState(false);
  const first = !data?.folder, typed = text ?? data?.suggested ?? '';
  const save = async (e) => {
    e.preventDefault(); setBusy(true); setWhy('');
    try { await call('PUT', 'folder', { path: typed }); await loadRuns(); setText(null); } catch (x) { setWhy(x.message); }
    setBusy(false);
  };
  if (!data) return html`<span class="soft">Looking</span>`;
  if (first && data.remote) return html`<span class="soft">Not chosen yet. Choose it on the computer that runs Sim Pilot.</span>`;
  if (!first && text === null) return html`<div class="folderfield"><${CopyField} text=${data.folder} label="Copy the folder" />${!data.remote && html`<button type="button" onClick=${() => setText(data.folder)}><${Icon} name="folder" />Change</button>`}</div>`;
  return html`<form class="folderfield" onSubmit=${save}>
    <input type="text" aria-label="Folder for the flights" autofocus spellcheck="false" autocomplete="off" value=${typed} aria-invalid=${!!why} onInput=${(e) => setText(e.target.value)} onKeyDown=${(e) => { if (e.key === 'Escape') { setText(null); setWhy(''); } }} />
    ${why && html`<p class="bad small" role="alert">${why}</p>`}
    <div class="folderkeys"><button type="submit" class="go" disabled=${busy || !typed.trim()}>${first ? 'Keep flights here' : 'Save'}</button>${!first && html`<button type="button" disabled=${busy} onClick=${() => { setText(null); setWhy(''); }}>Cancel</button>`}</div></form>`;
}

export function Settings() {
  const d = useUsage(), prefs = usePrefs(), { data } = useRuns(), [why, setWhy] = useState('');
  const [map, setMap] = useState(() => { try { return localStorage.getItem('map') in LAYERS ? localStorage.getItem('map') : 'terrain'; } catch { return 'terrain'; } });
  useEffect(() => { document.title = 'Settings, Sim Pilot'; refresh(); }, []);
  if (!d) return html`<${Loading} page="settings" name="Settings" text="Opening the settings" />`;
  const save = (change) => call('PUT', 'usage', change).then((x) => { setWhy(''); tell(x); }, (e) => setWhy(e.message));
  const picks = (k, label) => html`<select aria-label=${label} value=${d.prefs[k]} onChange=${(e) => save({ [k]: e.target.value })}>${d.models.map((m) => html`<option value=${m} selected=${m === d.prefs[k]}>${MODEL_NAMES[m]}</option>`)}</select>`;
  return html`<${Shell} page="settings" crumbs=${[['Settings']]}><div class="page settings">
    ${why && html`<p class="bad" role="alert">${why}</p>`}
    <section class="panel"><${Head} icon="palette">Appearance<//>
      <${Row} name="Theme" icon="light" help="System follows your computer's light or dark mode."><${Segments} label="Theme" value=${prefs.theme} set=${(v) => setPref('theme', v)} options=${[['system', 'System', 'system'], ['light', 'Light', 'light'], ['dark', 'Dark', 'dark']]} /><//>
      <${Row} name="Side menu" icon="menu" help="On wide screens. Tablets show the narrow menu, phones open it with the menu key."><${Segments} label="Side menu" value=${prefs.nav} set=${(v) => setPref('nav', v)} options=${[['full', 'Wide', 'expand'], ['rail', 'Narrow', 'collapse']]} /><//>
      <${Row} name="Flights" icon="flights" help="How the list of flights is shown."><${Segments} label="Flights view" value=${prefs.view} set=${(v) => setPref('view', v)} options=${[['grid', 'Cards', 'grid'], ['list', 'List', 'list']]} /><//>
      <${Row} name="Conversation" icon="chat" help="Show the conversation with Claude beside a flight, on wide screens."><${Segments} label="Conversation" value=${prefs.talk ? 'on' : 'off'} set=${(v) => setPref('talk', v === 'on')} options=${[['on', 'Shown', 'eye'], ['off', 'Hidden', 'hidden']]} /><//></section>
    <section class="panel"><${Head} icon="ai">Claude<//>
      <${Row} name="Model for ideas" icon="ai" help="Small requests: concepts, stories, routes, shots, fixes, critic.">${picks('quick', 'Model for ideas')}<//>
      <${Row} name="Most one idea may cost" icon="gauge"><${Num} label="In dollars" value=${d.prefs.quick_cap ?? undefined} min=${0.05} max=${1000} step="0.05" empty placeholder="no limit" set=${(v) => save({ quick_cap: v ?? null })} /><//>
      <${Row} name="Model for steps" icon="play" help="The skill at work: it invents, films, reviews, cuts and scores.">${picks('model', 'Model for steps')}<//>
      <${Row} name="Most one step may cost" icon="gauge" help="Applies to Invent, Cut and Music. Filming, reviewing and finishing are never cut off, because the aircraft could be flying."><${Num} label="In dollars" value=${d.prefs.cap ?? undefined} min=${0.05} max=${1000} step="0.5" empty placeholder="no limit" set=${(v) => save({ cap: v ?? null })} /><//></section>
    <section class="panel"><${Head} icon="map">Map<//>
      <${Row} name="Background" icon="scene" help="The terrain and street maps load tiles from OpenTopoMap or OpenStreetMap. No map loads nothing."><select aria-label="Map background" value=${map} onChange=${(e) => { setMap(e.target.value); try { localStorage.setItem('map', e.target.value); } catch { /* only for this visit */ } }}>${Object.entries(LAYERS).map(([k, l]) => html`<option value=${k} selected=${k === map}>${l.name}</option>`)}</select><//></section>
    <${Devices} />
    <section class="panel"><${Head} icon="folder">Files<//>
      <${Row} name="Flights are saved in" icon="folder" help="In out\\media of the folder you choose, where the sim-pilot skill in Claude Code finds them too. Changing it moves nothing: earlier flights, and the sounds in in\\media, stay in the old folder, and show again when you go back to it."><${Folder} data=${data} /><//></section>
  </div><//>`;
}
