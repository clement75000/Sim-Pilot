// The frame around every page: the side menu, the top bar, and what the app remembers about how it looks.
import { html, useEffect, useState } from './vendor/preact-htm.mjs';
import { call, link } from './editor.mjs';
import { Meter } from './usage.mjs';
import { title } from './words.mjs';

// Icons: 24 px line drawings, coloured by the text around them.
const PATHS = {
  flights: 'M3 13.5 21 4l-4.5 17-4.5-6.5L3 13.5ZM12 14.5 21 4',
  usage: 'M4 20V11M10 20V5M16 20v-6M21 20H3',
  settings: 'M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1',
  menu: 'M4 6h16M4 12h16M4 18h16',
  collapse: 'M15 6l-6 6 6 6M20 4v16',
  expand: 'M9 6l6 6-6 6M4 4v16',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  list: 'M4 6h16M4 12h16M4 18h16',
  columns: 'M4 4h7v16H4zM13 4h7v16h-7z',
  map: 'M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2V6ZM9 4v14M15 6v14',
  undo: 'M9 14 4 9l5-5M4 9h11a5 5 0 0 1 0 10h-3',
  redo: 'M15 14l5-5-5-5M20 9H9a5 5 0 0 0 0 10h3',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM20 20l-4-4',
  close: 'M6 6l12 12M18 6 6 18',
  chevron: 'M6 9l6 6 6-6',
  copy: 'M9 9h11v11H9zM5 15H4V4h11v1',
  chat: 'M4 5h16v11H9l-5 4V5Z',
  tool: 'M14 6a4 4 0 0 0-5 5l-5 5 3 3 5-5a4 4 0 0 0 5-5l-2.5 2.5-2.5-2.5L14 6Z',
  send: 'M4 12 20 4l-6 16-3-7-7-1Z',
  // actions
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  check: 'M5 12.5 10 17.5 19 7',
  done: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM8 12l3 3 5-6',
  ai: 'M11 3l1.8 5.2L18 10l-5.2 1.8L11 17l-1.8-5.2L4 10l5.2-1.8L11 3ZM19 15v6M16 18h6',
  stop: 'M7 7h10v10H7z',
  play: 'M8 5v14l11-7L8 5Z',
  pause: 'M7 5h3.5v14H7zM13.5 5H17v14h-3.5z',
  eye: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12ZM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
  hidden: 'M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6C3.7 8.4 2 12 2 12s3.6 7 10 7a9.7 9.7 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2',
  again: 'M20 11a8 8 0 0 0-14.8-4M4 3v4h4M4 13a8 8 0 0 0 14.8 4M20 21v-4h-4',
  up: 'M12 19V5M6 11l6-6 6 6',
  down: 'M12 5v14M6 13l6 6 6-6',
  back: 'M19 12H5M11 6l-6 6 6 6',
  next: 'M5 12h14M13 6l6 6-6 6',
  get: 'M12 4v11M7 10l5 5 5-5M4 20h16',
  fit: 'M3 12h4M17 12h4M12 3v4M12 17v4M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
  fullscreen: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5',
  windowed: 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5',
  open: 'M14 4h6v6M20 4l-9 9M18 14v6H4V6h6',
  allow: 'M12 3l8 3v6c0 4.5-3.5 8-8 9-4.5-1-8-4.5-8-9V6l8-3ZM8.5 12l2.5 2.5 4.5-5',
  forget: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10',
  // things
  story: 'M4 4h6a2 2 0 0 1 2 2v14a2 2 0 0 0-2-2H4V4ZM20 4h-6a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h6V4Z',
  scene: 'M3 20 9 9l4 6 3-4 5 9H3ZM16 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z',
  route: 'M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM18 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM8 17h7.5a3 3 0 0 0 0-6h-7a3 3 0 0 1 0-6H16',
  camera: 'M3 8h4l2-3h6l2 3h4v11H3V8ZM12 16a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
  folder: 'M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6Z',
  video: 'M3 6h12v12H3zM15 10l6-3v10l-6-3',
  cut: 'M6 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM8.1 7.9 20 20M8.1 16.1 20 4',
  music: 'M9 18V5l11-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM20 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  flag: 'M5 21V4M5 4h12l-2 4 2 4H5',
  image: 'M4 4h16v16H4zM4 16l5-5 4 4 3-3 4 4M15.5 10a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z',
  text: 'M6 3h9l4 4v14H6V3ZM14 3v5h5M9 13h7M9 17h7',
  pin: 'M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12ZM12 11.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z',
  plane: 'M12 2.5A1.5 1.5 0 0 1 13.5 4v5.5l7 4.5v2l-7-2.5v4.5l2 1.5v1.5l-3.5-1-3.5 1v-1.5l2-1.5v-4.5L3.5 16v-2l7-4.5V4A1.5 1.5 0 0 1 12 2.5Z',
  date: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 7v5l3 2',
  seat: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 21a8 8 0 0 1 16 0',
  cloud: 'M7 18a4 4 0 0 1-.6-8 6 6 0 0 1 11.6 1.5A3.5 3.5 0 0 1 17.5 18H7Z',
  alert: 'M12 3 2 20h20L12 3ZM12 10v4M12 17h.01',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 11v5M12 8h.01',
  gauge: 'M4 18a8 8 0 1 1 16 0M12 18l4-6',
  system: 'M3 4h18v12H3zM8 20h8M12 16v4',
  light: 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
  dark: 'M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z',
  palette: 'M12 21a9 9 0 1 1 9-9c0 2-1.5 3-3.5 3H16a2 2 0 0 0-1.5 3.3c.6.8 0 2.7-2.5 2.7ZM7.5 11.5h.01M10.5 7.5h.01M15.5 8.5h.01',
  map: 'M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2ZM9 4v14M15 6v14',
  device: 'M6 3h12v18H6zM11 18h2',
  key: 'M8 15a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 11h9M18 11v3M21 11v2',
  link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  power: 'M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0',
  // legs
  taxi: 'M5 12h14M13 6l6 6-6 6',
  takeoff: 'M3 20h18M4 16 19 8M13 7h6v6',
  land: 'M3 20h18M4 6l15 8M19 9v6h-6',
  circuit: 'M8 6h8a6 6 0 0 1 0 12H8A6 6 0 0 1 8 6Z',
  hold: 'M4 12h16M16 8l4 4-4 4',
  orbit: 'M21 12a9 9 0 1 1-3-6.7M21 3v5h-5',
};
export const Icon = ({ name }) =>
  html`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d=${PATHS[name]} /></svg>`;

/** A heading with its icon in front. */
export const Head = ({ as = 'h2', icon, children }) => {
  const Tag = as;
  return html`<${Tag} class="ih"><${Icon} name=${icon} /><span>${children}</span><//>`;
};

/** Puts text on the clipboard. Pages opened from another device are plain http, where the Clipboard API is missing. */
export async function toClipboard(text) {
  if (window.isSecureContext && navigator.clipboard) { try { await navigator.clipboard.writeText(text); return true; } catch { /* try the old way */ } }
  const t = document.createElement('textarea');
  t.value = text;
  t.readOnly = true;
  Object.assign(t.style, { position: 'fixed', top: '0', left: '0', opacity: '0' });
  document.body.append(t);
  t.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { /* not allowed */ }
  t.remove();
  return ok;
}

/** A key that copies `text`, and says for a moment that it did. `label` without `name` makes it an icon key. */
export function CopyButton({ text, label = 'Copy', name, class: cls = '' }) {
  const [state, setState] = useState(null);
  useEffect(() => { if (!state) return undefined; const t = setTimeout(() => setState(null), 1600); return () => clearTimeout(t); }, [state]);
  const said = name && (state === 'done' ? 'Copied' : state === 'fail' ? 'Select it and copy' : name);
  const tip = state === 'done' ? 'Copied' : state === 'fail' ? 'Could not copy: select it and copy' : label;
  return html`<button type="button" class=${`copybtn ${name ? '' : 'iconbtn'} ${cls}`} data-state=${state} aria-label=${name ? undefined : tip} title=${name ? undefined : tip}
    onClick=${async () => setState((await toClipboard(text)) ? 'done' : 'fail')}><${Icon} name=${state === 'done' ? 'check' : 'copy'} />${said && html`<span>${said}</span>`}</button>`;
}

/** Text to read or copy: an address, a path, a command. */
export const CopyField = ({ text, label }) =>
  html`<div class="copyfield"><code class="path">${text}</code><${CopyButton} text=${text} label=${label} /></div>`;

// How the app looks, kept in this browser.
const DEFAULTS = { theme: 'system', nav: 'full', view: 'grid', talk: true };
const ui = { prefs: { ...DEFAULTS }, listeners: new Set() };
try { Object.assign(ui.prefs, JSON.parse(localStorage.getItem('ui') || '{}')); } catch { /* private mode: defaults */ }
const applyTheme = () => { document.documentElement.style.colorScheme = ui.prefs.theme === 'system' ? '' : ui.prefs.theme; };
applyTheme();
export function setPref(k, v) {
  ui.prefs = { ...ui.prefs, [k]: v };
  try { localStorage.setItem('ui', JSON.stringify(ui.prefs)); } catch { /* only for this visit */ }
  applyTheme();
  for (const f of ui.listeners) f(ui.prefs);
}
export function usePrefs() {
  const [p, set] = useState(ui.prefs);
  useEffect(() => { ui.listeners.add(set); return () => ui.listeners.delete(set); }, []);
  return p;
}

// The flights, shared by the list and the side menu.
const runs = { data: null, why: '', listeners: new Set() };
export const loadRuns = () => call('GET', 'runs').then((d) => { runs.data = d; runs.why = ''; }, (e) => { runs.why = e.message; })
  .then(() => { for (const f of runs.listeners) f({ data: runs.data, why: runs.why }); });
export function useRuns() {
  const [s, set] = useState({ data: runs.data, why: runs.why });
  useEffect(() => {
    runs.listeners.add(set);
    loadRuns();
    addEventListener('focus', loadRuns);
    return () => { runs.listeners.delete(set); removeEventListener('focus', loadRuns); };
  }, []);
  return s;
}

/** Back to the top of the page: its content scrolls, not the window. */
export const toTop = () => document.querySelector('.content')?.scrollTo(0, 0);

export function useMedia(query) {
  const [on, setOn] = useState(() => matchMedia(query).matches);
  useEffect(() => { const m = matchMedia(query), f = () => setOn(m.matches); m.addEventListener('change', f); return () => m.removeEventListener('change', f); }, [query]);
  return on;
}

/** Fills the whole screen with the app, or gives it back. Hidden where the browser can't (iPhone). */
function FullScreen() {
  const [on, setOn] = useState(() => !!document.fullscreenElement);
  useEffect(() => { const f = () => setOn(!!document.fullscreenElement); document.addEventListener('fullscreenchange', f); return () => document.removeEventListener('fullscreenchange', f); }, []);
  if (!document.fullscreenEnabled) return null;
  const label = on ? 'Leave full screen' : 'Full screen';
  return html`<button type="button" class="iconbtn fullscreen" aria-label=${label} title=${label} aria-pressed=${on}
    onClick=${() => (on ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => {})}><${Icon} name=${on ? 'windowed' : 'fullscreen'} /></button>`;
}

/**
 * Whether Sim Pilot still answers. Every request tells; when none answered for 5 s, a ping asks (every 2 s while it is
 * down). The ping gives up after 4 s: from another device a lost computer hangs requests rather than refusing them.
 */
function Connection() {
  const [up, setUp] = useState(link.up);
  useEffect(() => {
    let timer, asking = false;
    const ask = () => {
      if (asking) return;
      asking = true;
      call('GET', 'ping', undefined, { wait: 4000 }).catch(() => {}).finally(() => { asking = false; });
    };
    const beat = () => {
      if (!document.hidden && (!link.up || Date.now() - link.at > 5000)) ask();
      timer = setTimeout(beat, 2000);
    };
    const back = () => { if (!document.hidden) ask(); };
    link.listeners.add(setUp);
    setUp(link.up);
    beat();
    addEventListener('online', back);
    addEventListener('offline', ask);
    document.addEventListener('visibilitychange', back);
    return () => { clearTimeout(timer); link.listeners.delete(setUp); removeEventListener('online', back); removeEventListener('offline', ask); document.removeEventListener('visibilitychange', back); };
  }, []);
  const tip = up ? 'Connected to Sim Pilot' : 'Sim Pilot is not answering. Trying again…';
  return html`<span class="conn" data-up=${String(up)} role="status" title=${tip}><span class="light" aria-hidden="true"></span><span class="label" aria-hidden="true">${up ? 'Connected' : 'Not connected'}</span><span class="sr">${tip}</span></span>`;
}

const PAGES = [['flights', '#/', 'Flights'], ['usage', '#usage', 'Usage'], ['settings', '#settings', 'Settings']];

/**
 * `crumbs`: [[name, href?]…]; `actions`: the page's own controls, at the right of the top bar.
 * `dense`: the page has a column of its own beside the content (a flight with its conversation), so
 * the menu narrows to a rail by itself until the screen is wide enough for three columns.
 */
export function Shell({ page, run, crumbs, actions, meter = true, dense = false, children }) {
  const prefs = usePrefs(), { data } = useRuns(), [open, setOpen] = useState(false), phone = useMedia('(max-width: 719px)'), tablet = useMedia('(max-width: 1099px)');
  const roomy = useMedia('(min-width: 1600px)'), auto = tablet || (dense && !roomy);
  useEffect(() => {
    if (!open) return undefined;
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    addEventListener('keydown', esc);
    document.querySelector('.nav a')?.focus();
    return () => removeEventListener('keydown', esc);
  }, [open]);
  const recent = (data?.runs ?? []).filter((r) => !r.error).slice(0, 6);
  const rail = prefs.nav === 'rail', nav = phone ? 'drawer' : auto ? 'rail' : prefs.nav;
  return html`<div class="shell" data-nav=${nav} data-auto=${auto} data-open=${phone && open}>
    <aside class="nav" aria-label="Sim Pilot">
      <div class="navhead"><a class="brand" href="#/"><img src="icon.svg" alt="" width="28" height="28" /><span class="label">Sim Pilot</span></a>
        <button type="button" class="iconbtn collapse" aria-label=${rail ? 'Widen the menu' : 'Narrow the menu'} onClick=${() => setPref('nav', rail ? 'full' : 'rail')}><${Icon} name=${rail ? 'expand' : 'collapse'} /></button>
        <button type="button" class="iconbtn shut" aria-label="Close the menu" onClick=${() => setOpen(false)}><${Icon} name="close" /></button></div>
      <nav class="pages"><ul>${PAGES.map(([k, href, name]) => html`<li><a href=${href} aria-current=${page === k ? 'page' : undefined} onClick=${() => setOpen(false)}><${Icon} name=${k} /><span class="label">${name}</span></a></li>`)}</ul></nav>
      ${recent.length > 0 && html`<nav class="recent" aria-labelledby="recent"><h2 id="recent">Recent flights</h2><ul>${recent.map((r) => html`<li><a href=${`#/${encodeURIComponent(r.id)}`} aria-current=${run === r.id ? 'page' : undefined} onClick=${() => setOpen(false)}>${title(r.slug)}</a></li>`)}</ul></nav>`}
      <div class="navfoot"><${Meter} /></div>
    </aside>
    <button type="button" class="scrim" tabindex="-1" aria-hidden="true" onClick=${() => setOpen(false)}></button>
    <div class="frame">
      <header class="topbar"><button type="button" class="iconbtn menu" aria-label="Open the menu" aria-expanded=${open} onClick=${() => setOpen(true)}><${Icon} name="menu" /></button>
        <nav class="crumbs" aria-label="You are here"><ol>${crumbs.map(([name, href], i) => html`<li>${href ? html`<a href=${href}>${name}</a>` : html`<span aria-current=${i === crumbs.length - 1 ? 'page' : undefined}>${name}</span>`}</li>`)}</ol></nav>
        <div class="actions"><${Connection} />${actions}${meter && html`<span class="topmeter"><${Meter} /></span>`}<${FullScreen} /></div></header>
      <div class="content">${children}</div>
    </div></div>`;
}

/** A section that folds. Its summary keeps a short line of what is inside. */
export const Fold = ({ name, icon, meta, open, children }) =>
  html`<details class="panel fold" open=${open}><summary>${icon ? html`<${Head} icon=${icon}>${name}<//>` : html`<h2>${name}</h2>`}${meta && html`<span class="small soft">${meta}</span>`}<${Icon} name="chevron" /></summary><div class="foldbody">${children}</div></details>`;

/** One choice out of a few, as a row of keys. */
export const Segments = ({ label, value, options, set }) =>
  html`<fieldset class="segments"><legend class="sr">${label}</legend>${options.map(([v, name, icon]) => html`<label data-on=${value === v}><input type="radio" name=${label} value=${v} checked=${value === v} onChange=${() => set(v)} />${icon && html`<${Icon} name=${icon} />`}<span>${name}</span></label>`)}</fieldset>`;
