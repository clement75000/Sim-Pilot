import { html, render, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { Folder, Settings, Usage } from './account.mjs';
import { call, Editor } from './editor.mjs';
import { Ask, Concepts, Ideas, useIdeas } from './ideas.mjs';
import { Flight, Scene, Shots, Story } from './sections.mjs';
import { CopyField, Head, Icon, loadRuns, Segments, setPref, Shell, toTop, useMedia, usePrefs, useRuns } from './shell.mjs';
import { open as openSounds, Sounds, useSounds } from './sounds.mjs';
import { Strip } from './strip.mjs';
import { Meter, Usual } from './usage.mjs';
import { Cleanup } from './clean.mjs';
import { Publish, toPost } from './publish.mjs';
import { Files, Talk, useWork, waiting, Work } from './work.mjs';
import { tabOf, title } from './words.mjs';

const STATES = { planned: ['Planned', 'route'], footage: ['Has footage', 'video'], filmed: ['Filmed', 'done'] };
const DAY = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
const when = (id) => { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(id); return m ? DAY.format(new Date(+m[1], m[2] - 1, +m[3])) : ''; };
const open = (id) => { location.hash = `#/${encodeURIComponent(id)}`; };

/** A flight as a card (grid) or a row (list). The whole card opens it; Copy sits above that. */
function FlightCard({ r, copy }) {
  const name = title(r.slug), link = r.error ? name : html`<a href=${`#/${encodeURIComponent(r.id)}`}>${name}</a>`;
  return html`<li class="run" key=${r.id}>
    <div class="what"><h3>${link}</h3><p class=${r.error ? 'bad small' : 'small soft'}>${r.error ?? (r.question || 'No story yet')}</p></div>
    <div class="where small">${r.place && html`<span title=${r.place}><${Icon} name="pin" />${r.place}</span>`}${r.aircraft && html`<span class="soft" title=${r.aircraft}><${Icon} name="plane" />${r.aircraft}</span>`}</div>
    <div class="when small">${STATES[r.state] && html`<span class="badge" data-state=${r.state}><${Icon} name=${STATES[r.state][1]} />${STATES[r.state][0]}</span>`}<span class="soft">${when(r.id)}</span></div>
    ${!r.error && html`<button class="copy" aria-label=${`Copy ${name}`} onClick=${() => copy(r)}><${Icon} name="copy" /><span>Copy</span></button>`}</li>`;
}

function Runs() {
  const { data, why: wrong } = useRuns(), prefs = usePrefs();
  const [why, setWhy] = useState(''), [name, setName] = useState(''), [copy, setCopy] = useState(null), [idea, setIdea] = useState(''), [busy, setBusy] = useState(false), [find, setFind] = useState('');
  const field = useRef();
  useEffect(() => { document.title = 'Sim Pilot'; }, []);
  const create = async (e) => { e.preventDefault(); try { open((await call('POST', 'runs', { name, copy: copy?.id })).id); } catch (x) { setWhy(x.message); } };
  const ideas = useIdeas('', null);
  const make = async (concept) => { setBusy(true); try { const id = (await call('POST', 'runs', { invent: true, concept })).id; loadRuns(); open(id); } catch (x) { setWhy(x.message); } setBusy(false); };
  const startCopy = (r) => { setCopy(r); setName(''); field.current.focus(); toTop(); };
  const words = find.trim().toLowerCase(), all = data?.runs ?? [];
  const shown = words ? all.filter((r) => [title(r.slug), r.question, r.place, r.aircraft].some((x) => x && String(x).toLowerCase().includes(words))) : all;
  return html`<${Shell} page="flights" crumbs=${[['Flights']]}><div class="page flights">
      <section class="hero panel" data-copy=${!!copy}><form class="compose stack" onSubmit=${(e) => { e.preventDefault(); ideas.ask('concepts', idea); }}><h1>What shall we film next?</h1>
          <label class="f"><span>A place, an aircraft or an idea. Leave it empty for a surprise.</span><textarea rows="2" value=${idea} placeholder="A Skyhawk escapes the Inn valley before a storm closes it" onInput=${(e) => setIdea(e.target.value)} /></label>
          <div class="row"><button class="go" disabled=${ideas.busy}><${Icon} name="ai" />Show me three flights</button><${Usual} step="concepts" /></div></form>
        <form class="new stack" onSubmit=${create} aria-labelledby="new-head"><h2 id="new-head">${copy ? `Copy ${title(copy.slug)}` : 'Or plan it yourself'}</h2><div class="inline"><label class="f"><span>Name of the flight</span><input ref=${field} value=${name} placeholder="Evening circuit" aria-describedby="new-hint" onInput=${(e) => setName(e.target.value)} /></label>
          <button class=${copy ? 'go' : ''} disabled=${!name.trim()}><${Icon} name=${copy ? 'copy' : 'plus'} />${copy ? 'Create the copy' : 'Start blank'}</button></div>${copy && html`<button type="button" class="quiet" onClick=${() => setCopy(null)}><${Icon} name="close" />Cancel the copy</button>`}<p id="new-hint" class="small soft">${copy ? 'A new flight with the same route, shots and story, to change as you like.' : 'An empty timeline to plan by hand. Ideas from Claude stay one click away.'}</p></form></section>
      ${ideas.why && html`<p class="bad" role="alert">${ideas.why}</p>`}<${Concepts} ideas=${ideas} choose=${make} busy=${busy} />
      <main class="stack">
        <div class="toolbar"><${Head} icon="flights">Your flights<//>${all.length > 0 && html`<span class="count">${all.length}</span>`}
          ${all.length > 0 && html`<label class="search"><${Icon} name="search" /><span class="sr">Find a flight</span><input type="search" value=${find} placeholder="Find a flight" onInput=${(e) => setFind(e.target.value)} /></label>
          <${Segments} label="Show flights as" value=${prefs.view} set=${(v) => setPref('view', v)} options=${[['grid', 'Cards', 'grid'], ['list', 'List', 'list']]} />`}</div>
        ${(why || wrong) && html`<p class="bad" role="alert">${why || wrong}</p>`}
        ${!data && !wrong && html`<ul class="cardgrid" aria-hidden="true">${[1, 2, 3].map((n) => html`<li class="run skeleton" key=${n}></li>`)}</ul>`}
        ${data && !all.length && html`<div class="panel empty"><${Head} as="h3" icon="flights">No flights yet<//><p class="soft">Describe one above and Claude offers three, or start a blank one and plan it yourself. Each flight is saved in</p><${CopyField} text=${data.folder} label="Copy the folder" /><p class="soft">where the sim-pilot skill in Claude Code finds it too.</p></div>`}
        ${all.length > 0 && !shown.length && html`<div class="panel empty"><${Head} as="h3" icon="search">No flight matches "${find.trim()}"<//><p class="soft">It looks in the names, stories, places and aircraft.</p><button type="button" onClick=${() => setFind('')}><${Icon} name="close" />Show all the flights</button></div>`}
        ${shown.length > 0 && html`<ul class=${prefs.view === 'list' ? 'panel list' : 'cardgrid'}>${shown.map((r) => html`<${FlightCard} key=${r.id} r=${r} copy=${startCopy} />`)}</ul>`}</main></div><//>`;
}

// The timeline edits heights and shot times, so it sits above the tabs that do; also during a preview or a flight.
const TIMELINE = ['flight', 'shots'];
const TABS = [['work', 'Make it', 'play', 'Make'], ['story', 'Story', 'story'], ['scene', 'Scene', 'scene'], ['flight', 'Flight', 'route'], ['shots', 'Shots', 'camera'], ['sounds', 'Sounds', 'music'], ['publish', 'Publish', 'flag'], ['files', 'Work files', 'folder', 'Files'], ['space', 'Space', 'trash']];
const SAVED = { saved: 'Saved', waiting: 'Saving', saving: 'Saving', failed: 'Not saved, trying again', conflict: 'Not saved' };
const SAVED_ICON = { saved: 'check', waiting: 'cloud', saving: 'cloud', failed: 'alert', conflict: 'alert' };

function Plan({ run }) {
  const [ed, setEd] = useState(null), [, tick] = useState(0), [why, setWhy] = useState(''), [tab, setTab] = useState(null), [sel, setSel] = useState(null), [all, setAll] = useState(false), [preview, setPreview] = useState(null);
  const prefs = usePrefs(), wide = useMedia('(min-width: 1280px)'), [talkOpen, setTalkOpen] = useState(false), [know, setKnow] = useState(false);
  // The Flight tab's large view, and how far the page was scrolled before it.
  const [big, setBig] = useState(false), scrolled = useRef(0), enlarged = big && tab === 'flight';
  // Close to what is selected; 3D although the map is what is usually shown; and whether it was opened from the Shots tab.
  const [close, setClose] = useState(false), [deep, setDeep] = useState(false), fromShots = useRef(false);
  const resize = (on, { shots = false, stay = false } = {}) => {
    const el = document.querySelector('.content'), back = !on && fromShots.current && !stay;
    if (on) scrolled.current = el.scrollTop;
    fromShots.current = on && shots;
    if (shots) setTab('flight'); else if (back) setTab('shots');
    setClose(shots);
    setDeep(shots);
    setBig(on);
    setTalkOpen(false);
    requestAnimationFrame(() => requestAnimationFrame(() => { el.scrollTop = on ? 0 : scrolled.current; document.querySelector(back ? '.see3d' : '.sizebtn')?.focus({ preventScroll: !back }); }));
  };
  useEffect(() => { if (tab !== 'flight') { setBig(false); setClose(false); setDeep(false); fromShots.current = false; } }, [tab]);
  useEffect(() => {
    if (!enlarged) return undefined;
    const esc = (e) => { if (e.key === 'Escape' && !e.defaultPrevented) resize(false); };
    addEventListener('keydown', esc);
    return () => removeEventListener('keydown', esc);
  }, [enlarged]);
  // One draft for Claude, whether typed under the steps or in the conversation: Invent uses it too.
  const [draft, setDraft] = useState('');
  const [post, setPost] = useState(null); // what is left to post, for the Publish tab's badge
  useEffect(() => {
    let editor, gone = false;
    call('GET', `runs/${encodeURIComponent(run)}`).then((d) => {
      if (gone) return;
      editor = new Editor(run, d, () => tick((n) => n + 1));
      document.title = `${title(d.scenario.slug || run)}, Sim Pilot`;
      setTab('work');
      setEd(editor);
    }, (e) => setWhy(e.message));
    const keys = (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || !editor) return;
      const k = e.key.toLowerCase();
      if (k === 'z' || k === 'y') { e.preventDefault(); if (k === 'y' || e.shiftKey) editor.redo(); else editor.undo(); }
      if (k === 's') { e.preventDefault(); editor.save(); }
    };
    const leave = () => editor?.close();
    addEventListener('keydown', keys);
    addEventListener('pagehide', leave);
    return () => { gone = true; editor?.close(); removeEventListener('keydown', keys); removeEventListener('pagehide', leave); };
  }, [run]);
  const [work, look] = useWork(run, () => { tick((n) => n + 1); ed?.lookOutside(); });
  const ideas = useIdeas(run, ed);
  const [found, lookSounds] = useSounds(run, tab === 'sounds', `${work?.turns.length}:${!!work?.turns.at(-1)?.busy}`);
  useEffect(() => { // again after each request: Cut makes the kit
    let gone = false;
    call('GET', `publish/${encodeURIComponent(run)}`).then((k) => { if (!gone) setPost(k.ready ? toPost(k) : null); }, () => {});
    return () => { gone = true; };
  }, [run, work?.turns.length, !!work?.turns.at(-1)?.busy]);
  const crumbs = [['Flights', '#/'], [ed ? title(ed.scenario.slug || run) : 'Flight']];
  if (why) return html`<${Shell} page="flights" run=${run} crumbs=${crumbs}><div class="page"><div class="panel empty"><${Head} icon="alert">This flight can't be opened<//><p class="bad">${why}</p><a class="button" href="#/"><${Icon} name="back" />Back to the flights</a></div></div><//>`;
  if (!ed) return html`<${Shell} page="flights" run=${run} crumbs=${crumbs}><div class="page"><p class="soft">Opening the flight</p></div><//>`;

  const select = (s, go) => { setSel(s); if (s && !enlarged && (go || s.kind === 'shot' || s.p !== undefined || s.kind === 'leg')) setTab(s.kind === 'shot' ? 'shots' : 'flight'); };
  const goTo = (p) => {
    const m = /^(legs|shots)\[(\d+)\](?:\.points\[(\d+)\])?/.exec(p.at);
    if (m) select(m[1] === 'shots' ? { kind: 'shot', i: +m[2] } : { kind: 'leg', i: +m[2], ...(m[3] && { p: +m[3] }) }, true);
    else setTab(tabOf(p.at));
  };
  const toFind = openSounds(ed.scenario, found);
  const r = ed.result, bad = r?.problems ?? [], shown = all ? bad : bad.slice(0, 3), heights = r?.heights;
  const known = r ? r.notes.length + (heights?.error ? 1 : 0) : 0;
  const question = waiting(work), planning = !['work', 'sounds', 'publish', 'files', 'space'].includes(tab), busy = !!work?.turns.at(-1)?.busy;
  const flush = async () => { await ed.save(); if (ed.saved !== 'saved') throw new Error('Your changes are not saved yet. Settle that first, then send it again.'); };
  const ask = async (say) => { await flush(); await call('POST', `work/${encodeURIComponent(run)}`, { step: 'ask', say, allow: [] }); look(); setTab('work'); };
  const shownEd = preview ? { scenario: preview.scenario, result: preview.result, edit() {} } : ed;
  const large = { on: enlarged, toggle: (stay) => resize(!enlarged, { stay }), see: () => resize(true, { shots: true }), close, setClose, deep, flat: () => setDeep(false), preview, shown: preview ? { ...shownEd, run: ed.run, film: ed.film, library: ed.library } : ed, toShots: () => (fromShots.current ? resize(false) : setTab('shots')),
    strip: html`<${Strip} docked ed=${shownEd} sel=${preview ? null : sel} select=${preview ? () => {} : select} />`, ideas: html`<${Ideas} ideas=${ideas} ed=${ed} preview=${preview} setPreview=${setPreview} />` };
  const Section = { story: Story, scene: Scene, flight: Flight, shots: Shots }[tab];
  const v = ed.verdict, skipped = v?.notes.some((n) => /not checked/.test(n));
  const talk = !enlarged && (wide ? prefs.talk : talkOpen), toggle = () => (enlarged ? (resize(false), wide ? setPref('talk', true) : setTalkOpen(true)) : wide ? setPref('talk', !prefs.talk) : setTalkOpen(!talkOpen));
  const actions = html`<span class=${`small saved ${ed.saved === 'failed' || ed.saved === 'conflict' ? 'bad' : 'soft'}`} role="status"><${Icon} name=${SAVED_ICON[ed.saved]} /><span>${SAVED[ed.saved]}</span></span>
    <span class="wide-only"><${Meter} run=${run} /></span>
    <button type="button" class="iconbtn" aria-label="Undo" disabled=${!ed.past.length} onClick=${() => ed.undo()}><${Icon} name="undo" /></button>
    <button type="button" class="iconbtn" aria-label="Redo" disabled=${!ed.future.length} onClick=${() => ed.redo()}><${Icon} name="redo" /></button>
    <button type="button" class="talkbtn" aria-pressed=${talk} aria-controls="talk" onClick=${toggle}><${Icon} name="chat" /><span class="label">Conversation</span>${(busy || question) && html`<span class="dot" role="img" aria-label=${busy ? 'Claude is working' : 'Claude is waiting for you'}></span>`}</button>`;
  return html`<${Shell} page="flights" run=${run} crumbs=${crumbs} actions=${actions} meter=${false} dense=${enlarged || (wide && talk)}><div class="workspace" data-talk=${talk}><div class="desk" data-large=${enlarged}>
    ${ed.saved === 'conflict' && html`<div class="conflict row" role="alert"><${Icon} name="alert" /><p>This flight was changed outside the app, perhaps by Claude Code, while you had changes of your own.</p><button onClick=${() => ed.takeTheirs()}><${Icon} name="get" />Load that version</button><button onClick=${() => ed.keepMine()}><${Icon} name="check" />Keep mine</button></div>`}
    ${ed.offline && html`<div class="conflict bad row" role="alert"><${Icon} name="alert" /><p>${ed.offline}</p></div>`}
    ${preview && html`<div class="conflict row" role="status"><${Icon} name="eye" /><p>Preview: <b>${preview.title}</b>. Nothing is changed yet.</p><button onClick=${() => setPreview(null)}><${Icon} name="back" />Back to mine</button></div>`}
    <div class="tabs" role="tablist">${TABS.map(([k, n, icon, short]) => { const c = bad.filter((p) => tabOf(p.at) === k).length; return html`<button role="tab" aria-selected=${tab === k} onClick=${() => setTab(k)}><${Icon} name=${icon} /><span class="tl" data-t=${n} data-short=${short ? 'true' : undefined}>${n}</span>${short && html`<span class="tl short" data-t=${short}>${short}</span>`}${c > 0 && html`<span class="n" aria-label=${`${c} to fix`}>${c}</span>`}${k === 'sounds' && !c && toFind > 0 && html`<span class="n todo" aria-label=${`${toFind} to find`}>${toFind}</span>`}${k === 'publish' && post?.places > 0 && html`<span class="n todo" title=${`${post.places} place${post.places === 1 ? '' : 's'} left to post${post.holes ? `, ${post.holes} placeholder${post.holes === 1 ? '' : 's'} to fill in` : ''}`} aria-label=${`${post.places} left to post`}>${post.places}</span>`}</button>`; })}</div>
    ${question && tab !== 'work' && html`<div class="conflict row" role="status"><${Icon} name="chat" /><p>${question}</p><button onClick=${() => setTab('work')}><${Icon} name="chat" />Answer</button></div>`}
    ${!enlarged && (TIMELINE.includes(tab) || preview || ed.plane) && html`<${Strip} ed=${shownEd} sel=${preview ? null : sel} select=${preview ? () => {} : select} />`}
    ${!enlarged && html`<${Ideas} ideas=${ideas} ed=${ed} preview=${preview} setPreview=${setPreview} />`}
    ${planning && !enlarged && html`<div class="status">${!r ? html`<ul><li>Working out the flight</li></ul>` : bad.length ? html`<ul>${shown.map((p) => html`<li class="withicon bad"><${Icon} name="alert" /><button onClick=${() => goTo(p)}>${p.message}</button></li>`)}
        ${bad.length > 3 && html`<li><button style=${{ color: 'var(--ink)' }} aria-expanded=${all} onClick=${() => setAll(!all)}>${all ? 'Show fewer' : `Show ${bad.length - 3} more`}</button></li>`}</ul>`
      : html`<ul><li class="withicon good"><${Icon} name="done" /><span><b>Nothing left to fix here.</b> <span id="check-what" class="small soft explain">The full check also asks the simulator and the installed aircraft.</span></span></li></ul>`}
      <div class="statusacts">${known > 0 && html`<button type="button" class="knowbtn" aria-expanded=${know} aria-controls="know" onClick=${() => setKnow(!know)}><${Icon} name="info" />${known} thing${known === 1 ? '' : 's'} to know<${Icon} name="chevron" /></button>`}
        ${bad.length > 0 && html`<${Ask} ideas=${ideas} kind="fix">Fix these with Claude<//>`}
        <button class=${bad.length ? '' : 'go'} aria-describedby=${bad.length ? null : 'check-what'} disabled=${ed.checking || ed.saved === 'conflict'} onClick=${() => ed.check()}><${Icon} name="done" />${ed.checking ? 'Checking' : 'Run the full check'}</button></div>
      ${know && known > 0 && html`<ul id="know" class="know small">${heights.error && html`<li>Ground heights can't be fetched now, so the hatched parts are not checked against the terrain. It tries again by itself.</li>`}${r.notes.map((n) => html`<li>${n.message}</li>`)}</ul>`}</div>`}
    ${planning && !enlarged && v && html`<div class="verdict" role="status"><div class="row"><${Head} icon=${!v.ok ? 'alert' : skipped ? 'info' : 'done'}>${!v.ok ? 'The full check found problems' : skipped ? 'Passed, but some of it was not checked' : 'This flight can be flown'}<//><button class="push" onClick=${() => { ed.verdict = null; tick((n) => n + 1); }}><${Icon} name="close" />Close</button></div>
      <ul>${v.problems.map((p) => html`<li>${p}</li>`)}${v.notes.map((n) => html`<li class="small">${n}</li>`)}</ul></div>`}
    <main role="tabpanel">${tab === 'work' ? html`<${Work} run=${run} work=${work} look=${look} flush=${flush} ideas=${ideas} ed=${ed} say=${draft} setSay=${setDraft} docked=${wide && talk} publish=${() => setTab('publish')} toFind=${toFind} sounds=${() => setTab('sounds')} />`
      : tab === 'sounds' ? html`<${Sounds} ed=${ed} found=${found} look=${lookSounds} select=${select} ask=${ask} busy=${busy || !!work?.elsewhere} />`
      : tab === 'publish' ? html`<${Publish} run=${run} when=${`${work?.turns.length}:${busy}`} ask=${ask} busy=${busy || !!work?.elsewhere} left=${setPost} />`
      : tab === 'files' ? html`<${Files} run=${run} work=${work} space=${() => setTab('space')} publish=${() => setTab('publish')} />`
      : tab === 'space' ? html`<${Cleanup} run=${run} look=${look} when=${`${work?.turns.length}:${work?.files.length}:${work?.files[0]?.at ?? ''}`} />` : html`<${Section} ed=${ed} sel=${sel} select=${select} ideas=${ideas} large=${large} />`}</main></div>
    ${talk && html`<div id="talk" class="talkcol"><${Talk} run=${run} work=${work} look=${look} flush=${flush} close=${toggle} say=${draft} setSay=${setDraft} /></div>`}
    ${talk && !wide && html`<button type="button" class="talkscrim" tabindex="-1" aria-hidden="true" onClick=${toggle}></button>`}</div><//>`;
}

/** Before anything else, the flights need a folder. */
function First({ data }) {
  useEffect(() => { document.title = 'Sim Pilot'; }, []);
  return html`<${Shell} page="flights" crumbs=${[['Flights']]}><div class="page"><main class="panel empty"><${Head} as="h1" icon="folder">Where should your flights be kept?<//>
      ${data.missing && html`<p class="bad" role="status">${data.missing} can't be found. If it is on a drive that isn't connected, connect it and keep the same folder.</p>`}
      <p class="soft">If you use the sim-pilot skill in Claude Code, choose the folder you use it in: both then share the same flights. A folder that isn't there is made. You can change it later in Settings.</p>
      <${Folder} data=${data} /></main></div><//>`;
}

function App() {
  const { data } = useRuns();
  const read = () => { try { return decodeURIComponent(location.hash.replace(/^#\/?/, '')); } catch { return ''; } };
  const [run, setRun] = useState(read);
  useEffect(() => { const on = () => { setRun(read()); toTop(); }; addEventListener('hashchange', on); return () => removeEventListener('hashchange', on); }, []);
  if (location.hash === '#usage') return html`<${Usage} />`;
  if (location.hash === '#settings') return html`<${Settings} />`;
  if (data && !data.folder) return html`<${First} data=${data} />`;
  return run ? html`<${Plan} key=${run} run=${run} />` : html`<${Runs} />`;
}
const root = document.getElementById('app');
root.textContent = '';
render(html`<${App} />`, root);
