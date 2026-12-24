// The sounds a flight asks for: what to search in the YouTube Audio Library, the files downloaded for it, and which one is which.
import { html, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
import { Pick, put, Text } from './parts.mjs';
import { CopyButton, CopyField, Head, Icon } from './shell.mjs';
import { clock, title } from './words.mjs';

const LICENCES = [['', 'Choose'], ['standard', 'No attribution required'], ['cc-by', 'Attribution required (CC BY)'], ['cc0', 'Public domain (CC0)'], ['own', 'I hold the rights']];
const STATES = { ready: ['Ready', 'done', 'good'], skipped: ['Skipped', 'close', 'soft'], wanted: ['To find', 'search', 'nextword'], missing: ['File not there', 'alert', 'bad'], licence: ['Say its licence', 'alert', 'bad'] };
const LIBRARY = 'https://www.youtube.com/audiolibrary';
const list = (x) => (Array.isArray(x) ? x : []);
export const asked = (sc) => list(sc?.sounds).filter((s) => s && typeof s === 'object');

/** As the skill's sounds.py says it. Until the files are known, a chosen one counts as there. */
export function stateOf(s, files) {
  if (s.skip) return 'skipped';
  if (!s.file) return 'wanted';
  if (files && !files.some((f) => f.name === s.file)) return 'missing';
  return !LICENCES.some(([k]) => k && k === s.licence) || (s.licence === 'cc-by' && !s.credit?.trim()) ? 'licence' : 'ready';
}
export const open = (sc, found) => asked(sc).filter((s) => !['ready', 'skipped'].includes(stateOf(s, found?.files))).length;

/** The files in the folder: asked for again while the tab is open, since downloads land there. */
export function useSounds(run, active, when) {
  const [found, setFound] = useState(null), poke = useRef(() => {});
  useEffect(() => {
    let timer, dead = false;
    const look = async () => {
      clearTimeout(timer);
      if (!document.hidden) try { const d = await call('GET', `sounds/${encodeURIComponent(run)}`); if (!dead) setFound(d); } catch { /* the page says when the app is not answering */ }
      if (!dead && active) timer = setTimeout(look, 4000);
    };
    poke.current = look;
    look();
    return () => { dead = true; clearTimeout(timer); };
  }, [run, active, when]);
  return [found, () => poke.current()];
}

function Sound({ s, n, ed, found, select }) {
  const files = found?.files ?? [], now = stateOf(s, found?.files), [word, icon, tone] = STATES[now], file = files.find((f) => f.name === s.file);
  const edit = (f, key) => ed.edit((x) => f(x.sounds[n]), key && `sound-${n}-${key}`);
  const choose = (name) => edit((x) => {
    const old = files.find((f) => f.name === name);
    delete x.skip;
    for (const k of ['file', 'licence', 'credit']) put(x, k, k === 'file' ? name : old?.[k] ?? undefined); // a licence said for an earlier flight
  });
  const likely = list(found?.suggest?.[s.id]).filter((x) => files.some((f) => f.name === x)), rest = files.map((f) => f.name).filter((x) => !likely.includes(x));
  const label = (x) => { const f = files.find((y) => y.name === x); return [x, f.seconds == null ? x : `${x} (${clock(f.seconds)})`]; };
  const shots = [...new Set(list(s.use).map((u) => u?.shot).filter(Boolean))], [a, b] = list(s.length);
  return html`<article data-state=${now}>
    <div class="row"><h3 class="ih"><${Icon} name="music" /><span>${title(s.id ?? `Sound ${n + 1}`)}</span></h3><span class=${`small push withicon ${tone}`}><${Icon} name=${icon} />${word}</span></div>
    ${s.why && html`<p>${s.why}</p>`}
    ${now !== 'skipped' && html`
      <dl>
        <dt>Look in</dt><dd>${s.kind === 'music' ? 'Music' : 'Sound effects'}</dd>
        <dt>Search</dt><dd class="terms">${list(s.search).map((w) => html`<${CopyButton} key=${w} text=${w} name=${w} />`)}</dd>
        ${s.filters && typeof s.filters === 'object' && html`<dt>Filters</dt><dd>${Object.entries(s.filters).map(([k, v]) => `${k}: ${v}`).join(', ')}</dd>`}
        ${b != null && html`<dt>Length</dt><dd>${clock(a)} to ${clock(b)}</dd>`}
        ${s.listen && html`<dt>Listen for</dt><dd>${s.listen}</dd>`}
        <dt>Heard in</dt><dd>${s.kind === 'music' ? 'the whole film and the Shorts' : shots.length ? shots.map((name, i) => {
          const at = ed.scenario.shots.findIndex((x) => x.name === name);
          return html`${i > 0 && ', '}${at < 0 ? html`<span class="bad">${name}, which is gone</span>` : html`<button type="button" class="quiet" onClick=${() => select({ kind: 'shot', i: at }, true)}>${name}</button>`}`;
        }) : 'no shot yet'}</dd>
      </dl>
      <${Pick} label="Your file" value=${s.file} set=${choose} options=${[['', files.length ? 'Choose the file' : 'No files yet'], ...(likely.length ? [{ label: 'Likely', options: likely.map(label) }] : []), ...(likely.length ? (rest.length ? [{ label: 'Others', options: rest.map(label) }] : []) : rest.map(label))]} />
      ${file && html`<audio controls preload="none" src=${`/sounds/${encodeURIComponent(file.name)}?v=${Math.round(file.at)}`} />`}
      ${s.file && html`<${Pick} label="Licence, as YouTube Studio shows it" value=${s.licence} options=${LICENCES} set=${(v) => edit((x) => { put(x, 'licence', v); if (v !== 'cc-by') delete x.credit; })} />`}
      ${s.file && s.licence === 'cc-by' && html`<${Text} area label="Attribution text, copied from Studio" value=${s.credit} set=${(v) => edit((x) => put(x, 'credit', v), 'credit')} />`}
      ${s.file && s.licence === 'standard' && html`<p class="small soft">For videos on YouTube. Publish will say which videos that means.</p>`}`}
    <div class="foot">${now === 'skipped' ? html`<button type="button" onClick=${() => edit((x) => { delete x.skip; })}><${Icon} name="undo" />Look for it after all</button>`
      : html`<button type="button" onClick=${() => edit((x) => { x.skip = true; })}><${Icon} name="close" />Do without it</button>`}</div></article>`;
}

export function Sounds({ ed, found, look, select, ask, busy }) {
  const [why, setWhy] = useState(''), [remote, setRemote] = useState(true), all = asked(ed.scenario), left = open(ed.scenario, found);
  useEffect(() => { call('GET', 'lan').then((v) => setRemote(!!v.remote), () => {}); }, []);
  const act = async (f) => { setWhy(''); try { await f(); } catch (e) { setWhy(e.message); } };
  if (found && !found.supported) return html`<div class="body"><div class="stack"><${Head} icon="music">The skill is too old for sounds<//><p>Update the media plugin in Claude Code, then start Sim Pilot again. Everything else works as before.</p></div></div>`;
  const wish = 'Write the list of sounds for this flight into `sounds` in the scenario: one music track and three to six effects at most, as the skill says. Change nothing else.';
  return html`<div class="body sounds"><div class="stack">
    <div class="row"><${Head} icon="music">${!all.length ? 'No sounds asked for yet' : left ? `${left} sound${left === 1 ? '' : 's'} to find` : 'The sounds are settled'}<//>
      ${!all.length && html`<button class="go push" disabled=${busy} onClick=${() => act(() => ask(wish))}><${Icon} name="ai" />Ask Claude for a list</button>`}</div>
    ${all.length > 0 && html`<p>Find each one in the YouTube Audio Library, download it into the folder below, then choose it here. Filming needn't wait: they are needed when the video is cut and mixed.</p>
      <p class="small soft">Search in English, as the titles are. For music, filter on "Attribution not required" to need no credit.</p>`}
    <div class="row"><a class="button" href=${LIBRARY} target="_blank" rel="noopener noreferrer"><${Icon} name="open" />Open the Audio Library</a>
      ${!remote && html`<button type="button" onClick=${() => act(() => call('POST', 'sounds', {}))}><${Icon} name="folder" />Open the folder</button>`}
      <button type="button" onClick=${look}><${Icon} name="again" />Look for new files</button></div>
    ${found && html`<${CopyField} text=${found.folder} label="Copy the folder" />`}
    ${why && html`<p class="bad" role="alert">${why}</p>`}
    ${all.length > 0 && html`<div class="cards">${ed.scenario.sounds.map((s, n) => s && typeof s === 'object' && html`<${Sound} key=${s.id ?? n} s=${s} n=${n} ed=${ed} found=${found} select=${select} />`)}</div>`}</div></div>`;
}
