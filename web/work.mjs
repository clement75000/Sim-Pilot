// Running the skill with buttons: the steps, what Claude is doing, its question, and what it made.
import { html, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
import { ClearPlan, Reset } from './clean.mjs';
import { Ask } from './ideas.mjs';
import { refresh, Usual, usedText } from './usage.mjs';
import { Md } from './md.mjs';
import { CopyButton, Fold, Head, Icon } from './shell.mjs';
import { ft } from './words.mjs';
import { useReader } from './reader.mjs';

export const STEP_ICONS = { invent: 'ai', film: 'video', review: 'eye', cut: 'cut', music: 'music', finish: 'flag', ask: 'chat' };
export const STEPS = [
  ['invent', 'Invent', 'Writes the story, the route, the shots and the sounds to find. Nothing is flown yet.', 'Invent the flight'],
  ['film', 'Film', 'Saves your flight, sets the scene, then flies and films by itself. The simulator must be running with Shot Director. Hands off the controls, and keep this window off the filmed screen.', 'Film it'],
  ['review', 'Review', 'Looks at every shot and films the bad ones again, up to three tries.', 'Review the footage'],
  ['cut', 'Cut', 'Makes the video, at least two Shorts, thumbnails and the text to publish. They are laid out in Publish, ready to post.', 'Make the cut'],
  ['music', 'Music', 'Fits the track you downloaded to every cut and mixes the sound effects in. Without a track, it makes a few samples and you pick one.', 'Make the music'],
  ['finish', 'Finish', 'Restores your own flight, keeps the lessons and the new camera moves.', 'Finish the run'],
];
const NAMES = { ...Object.fromEntries(STEPS.map((s) => [s[0], s[3]])), ask: 'Your request' };
export const waiting = (w) => { const t = w?.turns.at(-1); return t && !t.busy ? t.question || (t.refused.length ? 'Claude needs your permission to go on.' : '') : ''; };

/** The run's work, asked for again and again: often while Claude works. */
export function useWork(run, onEnd) {
  const [work, setWork] = useState(null), end = useRef(onEnd), was = useRef(false);
  end.current = onEnd;
  const poke = useRef(() => {});
  useEffect(() => {
    let timer, dead = false;
    const look = async () => {
      clearTimeout(timer);
      let busy = false;
      try {
        const w = await call('GET', `work/${encodeURIComponent(run)}`);
        if (dead) return;
        busy = !!w.turns.at(-1)?.busy;
        setWork(w);
        if (was.current && !busy) { end.current?.(); refresh(); }
        was.current = busy;
      } catch { /* the page says when the app is not answering */ }
      if (!dead) timer = setTimeout(look, busy ? 1500 : 5000);
    };
    poke.current = look;
    look();
    return () => { dead = true; clearTimeout(timer); };
  }, [run]);
  return [work, () => poke.current()];
}

const url = (run, path) => `/files/${encodeURIComponent(run)}/${path.split('/').map(encodeURIComponent).join('/')}`;
const size = (n) => (n > 1e6 ? `${ft(n / 1e6)} MB` : `${ft(Math.max(1, n / 1e3))} kB`);

export function File({ run, f, read }) {
  const src = `${url(run, f.path)}?v=${Math.round(f.at)}`, name = f.path.split('/').at(-1);
  return html`<figure class=${`file ${f.kind}`}>
    ${f.kind === 'video' ? html`<video controls preload="metadata" src=${src} />` : f.kind === 'audio' ? html`<audio controls preload="none" src=${src} />`
      : f.kind === 'image' ? html`<a href=${src} target="_blank" rel="noopener"><img loading="lazy" src=${src} alt=${name} /></a>` : ''}
    <figcaption>${f.kind === 'text' ? html`<a href=${src} target="_blank" rel="noopener" onClick=${read && f.path.endsWith('.md') ? (e) => { e.preventDefault(); read(f.path); } : undefined}><${Icon} name=${read && f.path.endsWith('.md') ? 'text' : 'open'} />${f.path}</a>` : f.path} <span class="soft">${size(f.size)}</span></figcaption></figure>`;
}

const KINDS = [['video', 'Videos', 'video'], ['audio', 'Sound', 'music'], ['image', 'Pictures', 'image'], ['text', 'Texts', 'text']];

/** What the flight made along the way, a fold per kind; publish/, what gets posted, is in the Publish tab. */
export function Files({ work, run, space, publish }) {
  const files = (work?.files ?? []).filter((f) => !f.path.startsWith('publish/')), first = KINDS.find(([k]) => files.some((f) => f.kind === k))?.[0], [read, reader] = useReader(run, {});
  return html`<div class="filesets"><p class="small soft withicon"><${Icon} name="flag" /><span>What Claude made along the way. What to post (the finished videos, thumbnails and texts) is in <button type="button" class="quiet" onClick=${publish}>Publish</button>.</span></p>${reader}${!files.length && html`<p class="soft withicon"><${Icon} name="folder" />Videos, sound, pictures and texts of this flight appear here as Claude makes them.</p>`}${KINDS.map(([k, n, icon]) => {
    const some = files.filter((f) => f.kind === k);
    return some.length > 0 && html`<${Fold} key=${k} name=${n} icon=${icon} open=${k === first} meta=${`${some.length} file${some.length === 1 ? '' : 's'}, ${size(some.reduce((a, f) => a + (f.size || 0), 0))}`}>
      <div class="files">${some.map((f) => html`<${File} key=${f.path} run=${run} f=${f} read=${read} />`)}</div><//>`;
  })}${files.length > 0 && html`<div><button type="button" onClick=${space}><${Icon} name="trash" />Free up space</button></div>`}</div>`;
}

function Cards({ run, turn, find, send, locked }) {
  const [on, setOn] = useState(() => turn.cards.filter((c) => turn.pick === 'many' && c.mark === 'bad').map((c) => c.title)), many = turn.pick === 'many';
  const flip = (t) => setOn(on.includes(t) ? on.filter((x) => x !== t) : [...on, t]);
  return html`<div class="stack"><div class="cards">${turn.cards.map((c) => { const f = find([c.file])[0]; return html`<article key=${c.title} data-on=${on.includes(c.title)}>${f && html`<${File} run=${run} f=${f} />`}
      <h3>${c.title}${c.mark === 'good' ? html` <span class="small good withicon"><${Icon} name="done" />good</span>` : c.mark === 'bad' ? html` <span class="small bad withicon"><${Icon} name="alert" />needs another try</span>` : ''}</h3>${c.text && html`<p class="small">${c.text}</p>`}
      ${turn.pick && html`<div class="foot">${many ? html`<label class="f ck"><input type="checkbox" checked=${on.includes(c.title)} onChange=${() => flip(c.title)} />Choose</label>` : html`<button disabled=${locked} onClick=${() => send(`I pick "${c.title}".`)}><${Icon} name="check" />Pick this one</button>`}</div>`}</article>`; })}</div>
    ${many && html`<div class="row"><button class="go" disabled=${locked || !on.length} onClick=${() => send(`I choose: ${on.join(', ')}.`)}><${Icon} name="next" />Go on with ${on.length} chosen</button><button disabled=${locked} onClick=${() => send('None of them, everything is fine as it is.')}><${Icon} name="check" />None, all is fine</button></div>`}</div>`;
}

/** `say`: the draft shared with the conversation. `docked`: the conversation is beside it, with its own box for the draft. */
export function Work({ run, work, look, flush, ideas, ed, say, setSay, docked, publish, toFind, sounds }) {
  const [why, setWhy] = useState(''), [sending, setSending] = useState(false);
  if (!work) return html`<p class="loading">Looking at what was done</p>`;
  const last = work.turns.at(-1), busy = last?.busy, locked = busy || sending || !!work.elsewhere;
  const next = STEPS.find(([k]) => !work.done.includes(k))?.[0];
  const send = async (step, words = '', allow = []) => {
    setSending(true);
    setWhy('');
    try {
      await flush(); // Claude reads the file: what is on screen must be in it
      await call('POST', `work/${encodeURIComponent(run)}`, { step, say: words, allow });
      setSay('');
    } catch (e) { setWhy(e.message); }
    setSending(false);
    look();
  };
  const stop = async () => { setWhy(''); try { await call('POST', `stop/${encodeURIComponent(run)}`, {}); } catch (e) { setWhy(e.message); } look(); };
  const files = (names) => names.map((n) => work.files.find((f) => f.path === n || f.path === n.replace(/^out\/media\/[^/]+\//, ''))).filter(Boolean);
  const steps = last?.steps ?? [], now = steps.filter((s) => s.kind === 'does').at(-1);
  const done = STEPS.filter(([k]) => work.done.includes(k)).length, answer = !busy && (!!last?.question || last?.refused.length > 0);
  // Your own words: right under what Claude said or asked.
  const composer = docked ? (answer ? html`<p class="small soft withicon"><${Icon} name="chat" /><span>Or answer in your own words in the conversation.</span></p>`
      : !busy && say.trim() && html`<p class="small soft withicon"><${Icon} name="chat" /><span>Invent starts from what you wrote in the conversation.</span></p>`)
    : !busy && html`<form class="stack" onSubmit=${(e) => { e.preventDefault(); if (say.trim()) send('ask', say); }}><label class="f"><span>${last?.question ? 'Or answer in your own words' : 'Ask for something, or for a change'}</span>
        <textarea rows="3" value=${say} placeholder=${last?.question ? '' : 'Make the turn more dramatic, with a storm coming in'} onInput=${(e) => setSay(e.target.value)} /></label><div><button disabled=${locked || !say.trim()}><${Icon} name="send" />${sending ? 'Sending' : 'Send'}</button></div></form>`;
  const toTurn = () => document.getElementById('turnnow')?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  // The steps keep their own place, first and never pushed down; what Claude does and says is beside them, or under them when narrow.
  return html`<div class="body work">
    <section class="stack rail" aria-labelledby="steps-head"><div class="row"><h2 id="steps-head" class="ih"><${Icon} name="flights" /><span>The steps of a flight</span></h2><span class="small soft push">${done} of ${STEPS.length} done</span></div>
      ${answer && html`<button type="button" class="jump" onClick=${toTurn}><${Icon} name="chat" />Claude asks you something<${Icon} name="chevron" /></button>`}
      <ol class="steps route">${STEPS.map(([k, n, what, go], i) => {
        const did = work.done.includes(k), on = k === next, running = busy && last.step === k, open = on || running;
        return html`<li key=${k} data-next=${on} data-done=${did} data-running=${running}><span class="num" aria-hidden="true">${did ? html`<${Icon} name="check" />` : i + 1}</span><div class="leg"><h3 class="ih"><span>${n}</span>${running ? html`<span class="small nextword withicon"><span class="pulse" aria-hidden="true"></span>working</span>` : did ? html`<span class="small good withicon"><${Icon} name="done" />done</span>` : on && html`<span class="small nextword">next</span>`}</h3><p id=${`step-${k}`} class=${open ? '' : 'sr'}>${what}</p><${Usual} step=${k} />
          ${on && !running && html`<div><button class=${last?.question ? '' : 'go'} disabled=${locked} onClick=${() => send(k, k === 'invent' ? say : '')}><${Icon} name=${STEP_ICONS[k]} />${go}</button></div>`}</div>
          ${!open && html`<button disabled=${locked} aria-describedby=${`step-${k}`} onClick=${() => send(k, k === 'invent' ? say : '')}><${Icon} name=${did ? 'again' : STEP_ICONS[k]} />${did ? 'Do it again' : go}</button>`}</li>`;
      })}</ol></section>
    <div class="stack now">
      ${why && html`<p class="bad" role="alert">${why}</p>`}
      ${toFind > 0 && !busy && next && next !== 'finish' && html`<div class="readypub row" role="status"><${Icon} name="music" /><div><b>${toFind} sound${toFind === 1 ? '' : 's'} to find</b><p class="small soft">${next === 'cut' || next === 'music' ? 'Add them, or do without them, before this step.' : 'You can film meanwhile. They are needed when the video is cut.'}</p></div><button type="button" class="push" onClick=${sounds}><${Icon} name="next" />Open Sounds</button></div>`}
      ${work.elsewhere && html`<p>Claude is working on another flight. <a href=${`#/${encodeURIComponent(work.elsewhere)}`}><${Icon} name="next" />Open it</a></p>`}
      ${!last && html`<p class="soft">Start with Invent, or plan the flight yourself in the other sections, with ideas from Claude where you want them, and only have it filmed.</p>`}
      ${last && html`<section id="turnnow" class="stack turnnow" aria-live="polite"><${Head} icon=${busy ? STEP_ICONS[last.step] ?? 'play' : last.stopped ? 'stop' : last.error ? 'alert' : last.question ? 'chat' : last.refused.length ? 'allow' : 'done'}>${busy ? `Working: ${NAMES[last.step].toLowerCase()}` : last.stopped ? 'Stopped' : last.error ? 'It did not work' : last.question ? last.question : last.refused.length ? 'Claude needs your permission to go on' : 'Done'}<//>
        ${busy && html`<p>${work.stopping ? 'Stopping. If the aircraft is flying, the pilot hands it back first.' : now?.text ?? 'Starting Claude Code'}</p>
          <div><button class="stop" disabled=${work.stopping} onClick=${stop}><${Icon} name="stop" />${work.stopping ? 'Stopping' : 'Stop'}</button></div>`}
        <p class="small soft">${usedText(last.used)}</p>
        ${last.error && html`<p class="bad withicon"><${Icon} name="alert" /><span>${last.error}</span></p>`}
        ${last.text && html`<${Md} class="say" text=${last.text} />`}
        ${!busy && files(last.files).length > 0 && html`<div class="files">${files(last.files).map((f) => html`<${File} key=${f.path} run=${run} f=${f} />`)}</div>`}
        ${!busy && last.cards.length > 0 && html`<${Cards} key=${work.turns.length} run=${run} turn=${last} find=${files} locked=${locked} send=${(x) => send('ask', x)} />`}
        ${!busy && last.refused.map((x) => html`<div class="beat" key=${x.what}><div class="row"><p>Claude wanted to do this, and it was refused:</p><${CopyButton} class="push" text=${x.what} label="Copy the command" /></div><pre>${x.what}</pre></div>`)}
        ${!busy && last.refused.length > 0 && html`<div class="row"><button class="go" disabled=${locked} onClick=${() => send('ask', 'I allowed what was refused. Go on.', last.refused.map((x) => x.rule))}><${Icon} name="allow" />Allow and go on</button><span class="small soft">From now on, for this flight, Claude may ${[...new Set(last.refused.map((x) => { const m = /^\w+\((.+) \*\)$/.exec(x.rule); return m ? `run any ${m[1]} command` : `use ${x.rule}`; }))].join(', ')} without asking</span></div>`}
        ${!busy && last.options.length > 0 && html`<div class="row">${last.options.map((o) => html`<button disabled=${locked} onClick=${() => send('ask', o)}>${o}</button>`)}</div>`}</section>`}
      ${composer}
      ${work.done.includes('cut') && !busy && html`<div class="readypub row" role="status"><${Icon} name="flag" /><div><b>Ready to publish</b><p class="small soft">The video, the Shorts, their thumbnails and every text to paste, by platform.</p></div><button class="go push" onClick=${publish}><${Icon} name="next" />Open Publish</button></div>`}
    <div class="stack side">
      ${ed.scenario.legs.length > 0 && !work.done.includes('film') && html`<div class="stack"><${Head} icon="eye">Before you film<//><p class="small soft">A demanding viewer looks for what would make people leave, and proposes the repair.</p><div><${Ask} ideas=${ideas} kind="critic">Ask a critic<//></div></div>`}
      ${steps.length > 0 && html`<details><summary class="withicon"><${Icon} name="tool" />What Claude did</summary><ol class="did">${steps.map((s) => html`<li class=${s.kind}><${Icon} name=${s.kind === 'says' ? 'chat' : 'tool'} />${s.kind === 'says' ? html`<${Md} text=${s.text} />` : html`<span>${s.text}</span>`}</li>`)}</ol></details>`}
      ${work.turns.length > 1 && html`<details><summary class="withicon"><${Icon} name="clock" />Earlier requests</summary><ol class="earlier">${work.turns.slice(0, -1).reverse().map((t) => html`<li><${Icon} name=${STEP_ICONS[t.step] ?? 'chat'} />
        <div class="turnhead"><b>${NAMES[t.step] ?? t.step}</b><span class="small soft">${at(t.at)}</span><span class="small soft push">${usedText(t.used)}</span></div>
        ${t.asked && html`<p class="asked">${t.asked}</p>`}${t.error || t.stopped ? html`<p class=${`say withicon ${t.error ? 'bad' : 'soft'}`}><${Icon} name=${t.error ? 'alert' : 'stop'} /><span>${t.error ?? 'Stopped'}</span></p>` : html`<${Md} class="say" text=${t.text} />`}</li>`)}</ol></details>`}
      <${ClearPlan} ed=${ed} busy=${!!work.turns.at(-1)?.busy} />
      <${Reset} run=${run} ed=${ed} flush=${flush} look=${look} work=${work} />
      <details><summary class="withicon"><${Icon} name="allow" />What Claude may do by itself</summary><p class="small" style=${{ paddingTop: '6px' }}>It works under your own Claude Code account, in your repository. It may read and change files there, search the web, and run Python, Node and ffmpeg, which is how the skill flies, films and edits. For any other command it stops, and you decide here. It never uploads or posts anything: the skill forbids it.</p></details></div></div></div>`;
}

const at = (t) => new Date(t * 1000).toLocaleString(undefined, { weekday: 'short', hour: '2-digit', minute: '2-digit' });

/** The conversation with Claude for this flight, in order: what was asked, what it did, what it said. A reply goes on from the last request. */
export function Talk({ run, work, look, flush, close, say, setSay }) {
  const [why, setWhy] = useState(''), [sending, setSending] = useState(false), end = useRef();
  const turns = work?.turns ?? [], last = turns.at(-1), busy = !!last?.busy, locked = busy || sending || !!work?.elsewhere;
  // The list alone: scrollIntoView would move the page too.
  useEffect(() => { const list = end.current?.parentElement; if (list) list.scrollTop = list.scrollHeight; }, [turns.length, last?.steps.length, busy]);
  useEffect(() => { const esc = (e) => { if (e.key === 'Escape' && matchMedia('(max-width: 1279px)').matches) close(); }; addEventListener('keydown', esc); return () => removeEventListener('keydown', esc); }, [close]);
  const send = async (e) => {
    e.preventDefault();
    if (!say.trim()) return;
    setSending(true);
    setWhy('');
    try { await flush(); await call('POST', `work/${encodeURIComponent(run)}`, { step: 'ask', say, allow: [] }); setSay(''); } catch (x) { setWhy(x.message); }
    setSending(false);
    look();
  };
  return html`<aside class="talk" aria-label="Conversation with Claude">
    <header class="talkhead"><${Icon} name="chat" /><div><h2>Conversation</h2><p class="small soft">${!work ? 'Looking' : busy ? 'Claude is working' : `${turns.length} request${turns.length === 1 ? '' : 's'}`}</p></div>
      <button type="button" class="iconbtn" aria-label="Hide the conversation" onClick=${close}><${Icon} name="close" /></button></header>
    <div class="thread" tabindex="0" role="log" aria-live="polite" aria-label="Messages">
      ${work && !turns.length && html`<p class="soft small hint">Nothing asked yet. Steps and requests for this flight show up here, with what Claude did and said.</p>`}
      ${turns.map((t, n) => {
        const says = t.steps.filter((x) => x.kind === 'says'), extra = says.length && says.at(-1).text.trim() === t.text.trim() ? t.steps.slice(0, t.steps.lastIndexOf(says.at(-1))) : t.steps;
        return html`<section class="turn" key=${n}>
          <div class="msg me"><p><b class="withicon"><${Icon} name=${STEP_ICONS[t.step] ?? 'chat'} />${NAMES[t.step] ?? t.step}</b>${t.asked && html`<br />${t.asked}`}</p><time class="small">${at(t.at)}</time></div>
          ${extra.map((x) => (x.kind === 'says' ? html`<div class="msg claude"><${Md} text=${x.text} /></div>` : html`<p class="tool small"><${Icon} name="tool" /><span>${x.text}</span></p>`))}
          ${t.busy && html`<p class="tool small working"><span class="pulse" aria-hidden="true"></span>Working</p>`}
          ${t.error ? html`<div class="msg claude bad"><p>${t.error}</p></div>` : t.text && html`<div class="msg claude"><${Md} text=${t.text} /></div>`}
          ${t.stopped && html`<p class="tool small"><${Icon} name="stop" /><span>Stopped</span></p>`}
          ${t.question && !t.busy && html`<p class="tool small ask"><${Icon} name="chat" /><span>Claude asks: ${t.question}</span></p>`}
          <p class="spent small soft">${usedText(t.used)}</p></section>`;
      })}
      <span ref=${end}></span></div>
    <form class="talkform" onSubmit=${send}>${why && html`<p class="bad small" role="alert">${why}</p>`}${work?.elsewhere && html`<p class="small soft">Claude is working on another flight.</p>`}
      <label class="sr" for="talk-say">Your message</label><textarea id="talk-say" rows="2" value=${say} placeholder=${last?.question ? 'Answer Claude' : 'Ask for something, or for a change'} disabled=${locked} onInput=${(e) => setSay(e.target.value)} onKeyDown=${(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send(e); }} />
      <button class="go iconbtn" aria-label="Send" disabled=${locked || !say.trim()}><${Icon} name="send" /></button></form>
  </aside>`;
}
