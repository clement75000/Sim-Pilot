import { html, render, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { call, Editor } from './editor.mjs';
import { Ask, Concepts, Ideas, useIdeas } from './ideas.mjs';
import { Flight, Scene, Shots, Story } from './sections.mjs';
import { Strip } from './strip.mjs';
import { Meter, Usage, Usual } from './usage.mjs';
import { Files, useWork, waiting, Work } from './work.mjs';
import { tabOf, title } from './words.mjs';

const STATES = { planned: 'Planned', footage: 'Has footage', filmed: 'Filmed' };
const DAY = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
const when = (id) => { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(id); return m ? DAY.format(new Date(+m[1], m[2] - 1, +m[3])) : ''; };
const open = (id) => { location.hash = `#/${encodeURIComponent(id)}`; };

function Runs() {
  const [data, setData] = useState(null), [why, setWhy] = useState(''), [name, setName] = useState(''), [copy, setCopy] = useState(null), [idea, setIdea] = useState(''), [busy, setBusy] = useState(false);
  const field = useRef();
  const load = () => call('GET', 'runs').then((d) => { setData(d); setWhy(''); }, (e) => setWhy(e.message));
  useEffect(() => { document.title = 'Sim Pilot'; load(); addEventListener('focus', load); return () => removeEventListener('focus', load); }, []);
  const create = async (e) => { e.preventDefault(); try { open((await call('POST', 'runs', { name, copy: copy?.id })).id); } catch (x) { setWhy(x.message); } };
  const ideas = useIdeas('', null);
  const make = async (concept) => { setBusy(true); try { open((await call('POST', 'runs', { invent: true, concept })).id); } catch (x) { setWhy(x.message); } setBusy(false); };
  return html`<div class="runs"><header class="appbar"><span class="brand"><img src="icon.svg" alt="" width="24" height="24" />Sim Pilot</span><${Meter} /></header>
    <div class="page">
      <section class="hero"><form class="panel compose stack" onSubmit=${(e) => { e.preventDefault(); ideas.ask('concepts', idea); }}><h1>What shall we film next?</h1>
          <label class="f"><span>A place, an aircraft or an idea. Leave it empty for a surprise.</span><textarea value=${idea} placeholder="A Skyhawk escapes the Inn valley before a storm closes it" onInput=${(e) => setIdea(e.target.value)} /></label>
          <div class="row"><button class="go" disabled=${ideas.busy}>Show me three flights</button><${Usual} step="concepts" /></div></form>
        <form class="panel new stack" onSubmit=${create}><h2>${copy ? `Copy ${title(copy.slug)}` : 'Or plan it yourself'}</h2><div class="inline"><label class="f"><span>Name of the flight</span><input ref=${field} value=${name} placeholder="Evening circuit" onInput=${(e) => setName(e.target.value)} /></label>
          <button class="go" disabled=${!name.trim()}>${copy ? 'Create the copy' : 'Start blank'}</button></div>${copy && html`<button type="button" class="quiet" onClick=${() => setCopy(null)}>Cancel the copy</button>`}<p class="small soft">${copy ? 'A new flight with the same route, shots and story, to change as you like.' : 'An empty timeline to plan by hand. Ideas from Claude stay one click away.'}</p></form></section>
      ${ideas.why && html`<p class="bad" role="alert">${ideas.why}</p>`}<${Concepts} ideas=${ideas} choose=${make} busy=${busy} />
      <main class="stack"><div class="row"><h2>Your flights</h2>${data?.runs.length > 0 && html`<span class="count">${data.runs.length}</span>`}</div>
        ${why && html`<p class="bad" role="alert">${why}</p>`}
        ${!data && !why && html`<p class="soft">Loading the flights</p>`}
        ${data && !data.runs.length && html`<div class="panel empty"><h3>No flights yet</h3><p class="soft">Describe one above and Claude offers three, or start a blank one and plan it yourself. Each flight is saved in</p><code>${data.folder}</code><p class="soft">where the sim-pilot skill in Claude Code finds it too.</p></div>`}
        ${data?.runs.length > 0 && html`<ul class="panel list">${data.runs.map((r) => html`<li class="run" key=${r.id}>
          <div class="what"><h3>${r.error ? title(r.slug) : html`<a href=${`#/${encodeURIComponent(r.id)}`}>${title(r.slug)}</a>`}</h3><p class=${r.error ? 'bad small' : 'small soft'}>${r.error ?? (r.question || 'No story yet')}</p></div>
          <div class="where small">${r.place && html`<span>${r.place}</span>`}${r.aircraft && html`<span class="soft">${r.aircraft}</span>`}</div>
          <div class="when small">${STATES[r.state] && html`<span class="badge" data-state=${r.state}>${STATES[r.state]}</span>`}<span class="soft">${when(r.id)}</span></div>
          ${!r.error && html`<button class="copy" aria-label=${`Copy ${title(r.slug)}`} onClick=${() => { setCopy(r); setName(''); field.current.focus(); scrollTo(0, 0); }}>Copy</button>`}</li>`)}</ul>`}</main></div></div>`;
}

const TABS = [['work', 'Make it'], ['story', 'Story'], ['scene', 'Scene'], ['flight', 'Flight'], ['shots', 'Shots'], ['files', 'Files']];
const SAVED = { saved: 'Saved', waiting: 'Saving', saving: 'Saving', failed: 'Not saved, trying again', conflict: 'Not saved' };

function Plan({ run }) {
  const [ed, setEd] = useState(null), [, tick] = useState(0), [why, setWhy] = useState(''), [tab, setTab] = useState(null), [sel, setSel] = useState(null), [all, setAll] = useState(false), [preview, setPreview] = useState(null);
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
  if (why) return html`<div class="empty" style=${{ padding: '40px 16px' }}><h2>This flight can't be opened</h2><p class="bad">${why}</p><a class="button" href="#/">Back to the flights</a></div>`;
  if (!ed) return html`<p class="loading">Opening the flight</p>`;

  const select = (s, go) => { setSel(s); if (s && (go || s.kind === 'shot' || s.p !== undefined || s.kind === 'leg')) setTab(s.kind === 'shot' ? 'shots' : 'flight'); };
  const goTo = (p) => {
    const m = /^(legs|shots)\[(\d+)\](?:\.points\[(\d+)\])?/.exec(p.at);
    if (m) select(m[1] === 'shots' ? { kind: 'shot', i: +m[2] } : { kind: 'leg', i: +m[2], ...(m[3] && { p: +m[3] }) }, true);
    else setTab(tabOf(p.at));
  };
  const r = ed.result, bad = r?.problems ?? [], shown = all ? bad : bad.slice(0, 3), heights = r?.heights;
  const question = waiting(work), planning = !['work', 'files'].includes(tab);
  const flush = async () => { await ed.save(); if (ed.saved !== 'saved') throw new Error('Your changes are not saved yet. Settle that first, then send it again.'); };
  const shownEd = preview ? { scenario: preview.scenario, result: preview.result, edit() {} } : ed;
  const Section = { story: Story, scene: Scene, flight: Flight, shots: Shots }[tab];
  const v = ed.verdict, skipped = v?.notes.some((n) => /not checked/.test(n));
  return html`<div><header class="top"><a class="button" href="#/">Flights</a><h1>${title(ed.scenario.slug || run)}</h1>
      <span class=${`small ${ed.saved === 'failed' || ed.saved === 'conflict' ? 'bad' : 'soft'}`} role="status">${SAVED[ed.saved]}</span>
      <div class="row push"><${Meter} run=${run} /><button disabled=${!ed.past.length} onClick=${() => ed.undo()}>Undo</button><button disabled=${!ed.future.length} onClick=${() => ed.redo()}>Redo</button></div></header>
    ${ed.saved === 'conflict' && html`<div class="conflict row" role="alert"><p>This flight was changed outside the app, perhaps by Claude Code, while you had changes of your own.</p><button onClick=${() => ed.takeTheirs()}>Load that version</button><button onClick=${() => ed.keepMine()}>Keep mine</button></div>`}
    ${ed.offline && html`<div class="conflict bad" role="alert">${ed.offline}</div>`}
    ${question && tab !== 'work' && html`<div class="conflict row" role="status"><p>${question}</p><button onClick=${() => setTab('work')}>Answer</button></div>`}
    ${preview && html`<div class="conflict row" role="status"><p>Preview: <b>${preview.title}</b>. Nothing is changed yet.</p><button onClick=${() => setPreview(null)}>Back to mine</button></div>`}
    <${Strip} ed=${shownEd} sel=${preview ? null : sel} select=${preview ? () => {} : select} />
    <${Ideas} ideas=${ideas} ed=${ed} preview=${preview} setPreview=${setPreview} />
    ${planning && html`<div class="status">${!r ? html`<ul><li>Working out the flight</li></ul>` : bad.length ? html`<ul>${shown.map((p) => html`<li><button onClick=${() => goTo(p)}>${p.message}</button></li>`)}
        ${bad.length > 3 && html`<li><button style=${{ color: 'var(--ink)' }} aria-expanded=${all} onClick=${() => setAll(!all)}>${all ? 'Show fewer' : `Show ${bad.length - 3} more`}</button></li>`}</ul>`
      : html`<ul><li><b>Nothing left to fix here.</b> The full check also asks the simulator and the installed aircraft.</li></ul>`}
      ${bad.length > 0 && html`<${Ask} ideas=${ideas} kind="fix">Fix these with Claude<//>`}
      <button class="go" disabled=${ed.checking || ed.saved === 'conflict'} onClick=${() => ed.check()}>${ed.checking ? 'Checking' : 'Run the full check'}</button></div>`}
    ${planning && v && html`<div class="verdict" role="status"><div class="row"><h2>${!v.ok ? 'The full check found problems' : skipped ? 'Passed, but some of it was not checked' : 'This flight can be flown'}</h2><button class="push" style=${{ minHeight: '44px', padding: '6px 14px', color: 'inherit' }} onClick=${() => { ed.verdict = null; tick((n) => n + 1); }}>Close</button></div>
      <ul>${v.problems.map((p) => html`<li>${p}</li>`)}${v.notes.map((n) => html`<li class="small">${n}</li>`)}</ul></div>`}
    ${planning && r && (r.notes.length > 0 || heights.error) && html`<details class="notes"><summary>${r.notes.length + (heights.error ? 1 : 0)} thing${r.notes.length + (heights.error ? 1 : 0) === 1 ? '' : 's'} to know</summary><ul style=${{ paddingBottom: '8px' }}>${heights.error && html`<li>Ground heights can't be fetched now, so the hatched parts are not checked against the terrain. It tries again by itself.</li>`}${r.notes.map((n) => html`<li>${n.message}</li>`)}</ul></details>`}
    <div class="tabs" role="tablist">${TABS.map(([k, n]) => { const c = bad.filter((p) => tabOf(p.at) === k).length; return html`<button role="tab" aria-selected=${tab === k} onClick=${() => setTab(k)}>${n}${c > 0 && html`<span class="n" aria-label=${`${c} to fix`}>${c}</span>`}</button>`; })}</div>
    <main role="tabpanel">${tab === 'work' ? html`<${Work} run=${run} work=${work} look=${look} flush=${flush} ideas=${ideas} ed=${ed} />` : tab === 'files' ? html`<${Files} run=${run} work=${work} />` : html`<${Section} ed=${ed} sel=${sel} select=${select} ideas=${ideas} />`}</main></div>`;
}

function App() {
  const read = () => { try { return decodeURIComponent(location.hash.replace(/^#\/?/, '')); } catch { return ''; } };
  const [run, setRun] = useState(read);
  useEffect(() => { const on = () => { setRun(read()); scrollTo(0, 0); }; addEventListener('hashchange', on); return () => removeEventListener('hashchange', on); }, []);
  if (location.hash === '#usage') return html`<${Usage} />`;
  return run ? html`<${Plan} key=${run} run=${run} />` : html`<${Runs} />`;
}
const root = document.getElementById('app');
root.textContent = '';
render(html`<${App} />`, root);
