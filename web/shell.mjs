// The frame around every page: the side menu, the top bar, and what the app remembers about how it looks.
import { html, useEffect, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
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
  undo: 'M9 14 4 9l5-5M4 9h11a5 5 0 0 1 0 10h-3',
  redo: 'M15 14l5-5-5-5M20 9H9a5 5 0 0 0 0 10h3',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM20 20l-4-4',
  close: 'M6 6l12 12M18 6 6 18',
  chevron: 'M6 9l6 6 6-6',
  copy: 'M9 9h11v11H9zM5 15H4V4h11v1',
  chat: 'M4 5h16v11H9l-5 4V5Z',
  tool: 'M14 6a4 4 0 0 0-5 5l-5 5 3 3 5-5a4 4 0 0 0 5-5l-2.5 2.5-2.5-2.5L14 6Z',
  send: 'M4 12 20 4l-6 16-3-7-7-1Z',
};
export const Icon = ({ name }) =>
  html`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d=${PATHS[name]} /></svg>`;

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

export function useMedia(query) {
  const [on, setOn] = useState(() => matchMedia(query).matches);
  useEffect(() => { const m = matchMedia(query), f = () => setOn(m.matches); m.addEventListener('change', f); return () => m.removeEventListener('change', f); }, [query]);
  return on;
}

const PAGES = [['flights', '#/', 'Flights'], ['usage', '#usage', 'Usage'], ['settings', '#settings', 'Settings']];

/** `crumbs`: [[name, href?]…]; `actions`: the page's own controls, at the right of the top bar. */
export function Shell({ page, run, crumbs, actions, meter = true, children }) {
  const prefs = usePrefs(), { data } = useRuns(), [open, setOpen] = useState(false), phone = useMedia('(max-width: 719px)'), tablet = useMedia('(max-width: 1099px)');
  useEffect(() => {
    if (!open) return undefined;
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    addEventListener('keydown', esc);
    document.querySelector('.nav a')?.focus();
    return () => removeEventListener('keydown', esc);
  }, [open]);
  const recent = (data?.runs ?? []).filter((r) => !r.error).slice(0, 6);
  const rail = prefs.nav === 'rail', nav = phone ? 'drawer' : tablet ? 'rail' : prefs.nav;
  return html`<div class="shell" data-nav=${nav} data-auto=${tablet} data-open=${phone && open}>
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
        <div class="actions">${actions}${meter && html`<span class="topmeter"><${Meter} /></span>`}</div></header>
      <div class="content">${children}</div>
    </div></div>`;
}

/** A section that folds. Its summary keeps a short line of what is inside. */
export const Fold = ({ name, meta, open, children }) =>
  html`<details class="panel fold" open=${open}><summary><h2>${name}</h2>${meta && html`<span class="small soft">${meta}</span>`}<${Icon} name="chevron" /></summary><div class="foldbody">${children}</div></details>`;

/** One choice out of a few, as a row of keys. */
export const Segments = ({ label, value, options, set }) =>
  html`<fieldset class="segments"><legend class="sr">${label}</legend>${options.map(([v, name, icon]) => html`<label data-on=${value === v}><input type="radio" name=${label} value=${v} checked=${value === v} onChange=${() => set(v)} />${icon && html`<${Icon} name=${icon} />`}<span>${name}</span></label>`)}</fieldset>`;
