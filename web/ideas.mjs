// Ideas from Claude, inside the planner: asked with a button, tried by the app, previewed on the timeline, used with one click.
import { html, useEffect, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
import { clock, needs } from './words.mjs';
import { Head, Icon } from './shell.mjs';
import { refresh, Usual, usedText } from './usage.mjs';
import { Drawing } from './take.mjs';

const THINKING = { story: 'Thinking of other stories', sharpen: 'Sharpening the story', scene: 'Thinking of light and weather', route: 'Drawing other routes', shots: 'Planning the shots',
  shot: 'Thinking of other shots', take: 'Drawing camera moves', fix: 'Working out a fix', critic: 'Watching it as a critic', concepts: 'Inventing three flights' };
const HEAD = { story: 'Other stories', sharpen: 'A sharper story', scene: 'Other light and weather', route: 'Other routes', shots: 'A shot plan', shot: 'Other ideas for the shot', take: 'New camera moves', fix: 'Ways to fix it', critic: 'What a critic would change' };
const PARTS = { legs: 'route', shots: 'shots', story: 'story', shorts: 'Shorts', sounds: 'sounds', axes: 'what makes it different', weather: 'weather', time: 'time', date: 'date', premise: 'premise', hook: 'hook', title: 'aircraft', aircraft: 'aircraft', start: 'start', place: 'place' };

/** One request at a time per flight; `ed` null is the front page. Ideas are tried again whenever the plan changes. */
export function useIdeas(run, ed) {
  const [view, setView] = useState({ kind: null }), [why, setWhy] = useState('');
  const send = async (body = {}) => {
    try {
      const v = await call('POST', `ideas/${encodeURIComponent(run)}`, { scenario: ed?.scenario, ...body });
      setView(v);
      setWhy('');
      if (!v.busy && v.kind) refresh();
      return v;
    } catch (e) { setWhy(e.message); return null; }
  };
  const pending = view.busy || view.proposals?.some((p) => p.result.pending);
  useEffect(() => { if (ed || run === '') send(); }, [ed, view.busy ? null : ed?.revision]);
  useEffect(() => { if (!pending) return; const t = setTimeout(send, 1200); return () => clearTimeout(t); }, [view]);
  return { ...view, why, send, ask: (kind, say, target) => { setView({ kind, busy: true, proposals: [], concepts: [], moves: [], target }); send({ kind, say, target }).then((v) => v || send()); }, stop: () => send({ stop: true }), close: () => send({ close: true }) };
}

export function Ask({ ideas, kind, target, children, disabled }) {
  return html`<span class="ask"><button type="button" class="ai" disabled=${ideas.busy || disabled} onClick=${() => ideas.ask(kind, '', target)}><${Icon} name="ai" />${children}</button><${Usual} step=${kind} /></span>`;
}

function Working({ ideas }) {
  return html`<div class="row" role="status"><b>${THINKING[ideas.kind]}</b>${ideas.used && html`<span class="small soft">${usedText(ideas.used)}</span>`}<span class="pulse" aria-hidden="true"></span><button class="push" onClick=${ideas.stop}><${Icon} name="stop" />Stop</button></div>`;
}

export function Ideas({ ideas, ed, preview, setPreview }) {
  const [wish, setWish] = useState('');
  if (!ideas.kind && !ideas.why) return null;
  if (ideas.kind === 'take' && !ideas.busy) return html`<${Moves} ideas=${ideas} ed=${ed} />`;
  const now = ed.result, use = (p) => {
    setPreview(null);
    ed.edit((s) => { for (const k of Object.keys(s)) delete s[k]; Object.assign(s, structuredClone(p.scenario)); });
    if (ideas.kind !== 'critic') ideas.close();
  };
  return html`<section class="ideas">${ideas.why && html`<p class="bad" role="alert">${ideas.why}</p>`}
    ${ideas.busy ? html`<${Working} ideas=${ideas} />` : ideas.kind && html`
      <div class="row"><${Head} icon="ai">${HEAD[ideas.kind]}<//>${ideas.used && html`<span class="small soft">${usedText(ideas.used)}</span>`}<button class="push" onClick=${() => { setPreview(null); ideas.close(); }}><${Icon} name="close" />Close</button></div>
      ${ideas.error && html`<p class="bad">${ideas.error}</p>`}
      ${!ideas.error && !ideas.proposals.length && html`<p>${ideas.failed ? 'What came back doesn\'t fit this flight any more. Ask again.' : 'Claude had nothing to propose.'}</p>`}
      <div class="cards">${ideas.proposals.map((p, i) => { const on = preview?.id === `${ideas.id}${i}`, d = Math.round(p.result.seconds - (now?.seconds ?? 0)); return html`<article data-on=${on}><h3>${p.title}</h3><p>${p.text}</p>
        <p class="small soft">Changes the ${[...new Set(p.parts.map((x) => PARTS[x] ?? x))].join(', ')}.${Math.abs(d) > 5 ? ` The flight becomes ${clock(p.result.seconds)} long instead of ${clock(now?.seconds ?? 0)}.` : ''}</p>
        <p class="small">${p.result.pending ? 'Checking it against the terrain' : html`${p.solved > 0 && html`<b class="good"><${Icon} name="done" />Solves ${p.solved} problem${p.solved === 1 ? '' : 's'}. </b>`}${p.new.length ? html`<span class="bad"><${Icon} name="alert" />Brings ${p.new.length} new: ${p.new[0]}</span>` : 'Brings no new problem.'}`}</p>
        <div class="row foot"><button aria-pressed=${on} onClick=${() => setPreview(on ? null : { id: `${ideas.id}${i}`, scenario: p.scenario, result: p.result, title: p.title })}><${Icon} name=${on ? 'back' : 'eye'} />${on ? 'Back to mine' : 'Preview'}</button><button class="go" onClick=${() => use(p)}><${Icon} name="check" />Use this</button></div></article>`; })}</div>
      <form class="row wish" onSubmit=${(e) => { e.preventDefault(); setPreview(null); ideas.ask(ideas.kind === 'shot' ? 'shots' : ideas.kind, wish); setWish(''); }}><input aria-label="What should it be like?" placeholder="Not quite? Say what it should be like" value=${wish} onInput=${(e) => setWish(e.target.value)} /><button><${Icon} name="again" />Ask again</button><${Usual} step=${ideas.kind} /></form>`}</section>`;
}

/** Camera moves Claude drew: kept for every flight, and put on the shot they were asked for. */
function Moves({ ideas, ed }) {
  const [wish, setWish] = useState(''), [why, setWhy] = useState('');
  const n = ideas.target?.shot, name = ideas.target?.name, i = ed.scenario.shots[n]?.name === name ? n : ed.scenario.shots.findIndex((s) => s.name === name), shot = ed.scenario.shots[i];
  const keep = async (m, use) => {
    setWhy('');
    try {
      const got = await call('POST', `takes/${encodeURIComponent(ed.run)}`, { id: ideas.id, n: m.n });
      ed.moves(got.library);
      if (use) { ed.edit((s) => { s.shots[i].take = got.take; }); ideas.close(); } else ideas.send();
    } catch (e) { setWhy(e.message); }
  };
  return html`<section class="ideas">
    <div class="row"><${Head} icon="camera">${HEAD.take}<//>${ideas.used && html`<span class="small soft">${usedText(ideas.used)}</span>`}<button class="push" onClick=${ideas.close}><${Icon} name="close" />Close</button></div>
    ${(ideas.error || ideas.why || why) && html`<p class="bad" role="alert">${ideas.error || ideas.why || why}</p>`}
    ${!ideas.error && !ideas.moves?.length && html`<p>None of what came back can be played by Shot Director. Ask again.</p>`}
    ${ideas.failed > 0 && ideas.moves?.length > 0 && html`<p class="small soft">${ideas.failed} more could not be played by Shot Director, so ${ideas.failed === 1 ? 'it is' : 'they are'} left out.</p>`}
    <div class="cards">${ideas.moves?.map((m) => html`<article data-on=${!!m.kept}><h3>${m.take.title}</h3><${Drawing} take=${m.take} /><p>${m.take.description}</p><p class="small soft">${m.text}</p>
      <p class="small">${m.sec} s${m.take.shots.length > 1 ? `, a sequence of ${m.take.shots.length}` : ''}. ${needs(m.take.when)}</p>
      <div class="row foot">${m.kept ? html`<span class="good withicon small" role="status"><${Icon} name="done" />Kept under Made here</span>` : html`<button onClick=${() => keep(m, false)}><${Icon} name="plus" />Keep for later</button>`}
        ${shot && !shot.head && html`<button class="go" onClick=${() => keep(m, true)}><${Icon} name="check" />Use for ${shot.name || `shot ${i + 1}`}</button>`}</div></article>`)}</div>
    <form class="row wish" onSubmit=${(e) => { e.preventDefault(); ideas.ask('take', wish, { ...ideas.target, again: true }); setWish(''); }}><input aria-label="What should it be like?" placeholder="Not quite? Say what it should be like" value=${wish} onInput=${(e) => setWish(e.target.value)} /><button><${Icon} name="again" />Ask again</button><${Usual} step="take" /></form></section>`;
}

const FACTS = [['pin', 'Where', (c) => `${c.place}${c.airport ? `, ${c.airport}` : ''}`], ['light', 'Light', (c) => c.light], ['info', 'Question', (c) => c.question], ['ai', 'New', (c) => c.different]];

/** The front page: three concepts for the price of a small request, before the skill does the real work on one. */
export function Concepts({ ideas, choose, busy }) {
  if (!ideas.kind) return null;
  return html`<section class="ideas concepts">${ideas.busy ? html`<${Working} ideas=${ideas} />` : html`
    <div class="row"><${Head} icon=${ideas.error ? 'alert' : 'ai'}>${ideas.error ? 'It did not work' : 'Which one shall we make?'}<//>${ideas.used && html`<span class="small soft">${usedText(ideas.used)}</span>`}<button class="push" onClick=${ideas.close}><${Icon} name="close" />Close</button></div>
    ${ideas.error && html`<p class="bad">${ideas.error}</p>`}
    <div class="cards">${ideas.concepts.map((c) => html`<article><h3>${c.title}</h3><p>${c.pitch}</p><dl class="small">${FACTS.map(([icon, name, of]) => html`<div><dt><${Icon} name=${icon} />${name}</dt><dd>${of(c)}</dd></div>`)}</dl>
      <div class="row foot"><button class="go" disabled=${busy} onClick=${() => choose(c)}><${Icon} name="next" />Make this one</button><${Usual} step="invent" /></div></article>`)}</div>`}</section>`;
}
