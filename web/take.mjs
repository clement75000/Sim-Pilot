// Camera moves: a drawing of one, the form that asks Claude for new ones, and the way of a new one into Shot Director's pack.
import { html, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
import { Pick } from './parts.mjs';
import { trace } from './camera.mjs';
import { Head, Icon, toTop } from './shell.mjs';
import { Usual } from './usage.mjs';
import { clock, moveGroups, needs } from './words.mjs';

// The drawing ---------------------------------------------------------------------------------------
const VIEW = { captain: 'the captain\'s seat', 'first-officer': 'the first officer\'s seat', tail: 'the fin', belly: 'under the belly' };

/** The camera's path from above and from the left, with the aircraft it was drawn on. */
export function Drawing({ take }) {
  const { wingspanM: w, lengthM: l, noseM: nose } = take.fit, lines = take.shots.map(trace), seen = lines.filter(Boolean);
  const views = take.shots.filter((s) => s.kind === 'view');
  if (!seen.length) return html`<p class="small soft">Uses the aircraft's own cameras: ${views.map((s) => VIEW[s.view.role] ?? s.view.role?.replace('-', ' ') ?? `view ${s.view.index}`).join(', ')}.</p>`;
  const all = [...seen.flat(), [w / 2, 0, nose], [-w / 2, 0, nose - l], [0, l * 0.2, nose]];
  const side = (name, u, v, craft) => {
    const us = all.map(u), vs = all.map(v), size = Math.max(Math.max(...us) - Math.min(...us), Math.max(...vs) - Math.min(...vs), 1) * 1.16;
    const cu = (Math.max(...us) + Math.min(...us)) / 2, cv = (Math.max(...vs) + Math.min(...vs)) / 2;
    const at = (p) => [((u(p) - cu) / size + 0.5) * 120, ((v(p) - cv) / size + 0.5) * 120], xy = (p) => at(p).map((n) => n.toFixed(1)).join(' ');
    return html`<figure><svg viewBox="0 0 120 120" role="img" aria-label=${`Camera path ${name}`}>
      ${craft.map((c) => html`<path class="craft" d=${`M${c.map(xy).join('L')}`} />`)}
      ${lines.map((pts) => pts && html`<path class="way" d=${`M${pts.map(xy).join('L')}`} />`)}
      ${lines.map((pts, i) => { if (!pts) return null; const [x, y] = at(pts[0]), [ex, ey] = at(pts.at(-1)); return html`<circle class="from" cx=${x} cy=${y} r="3" /><circle class="to" cx=${ex} cy=${ey} r="3" />${lines.length > 1 && html`<text x=${Math.min(112, x + 5)} y=${Math.max(9, y - 4)}>${i + 1}</text>`}`; })}
    </svg><figcaption class="small soft">${name}</figcaption></figure>`;
  };
  const mid = nose - l * 0.35, tail = nose - l;
  return html`<div class="drawing">${side('From above, nose up', (p) => p[0], (p) => -p[2], [[[0, 0, nose], [0, 0, tail]], [[-w / 2, 0, mid], [w / 2, 0, mid]], [[-w / 6, 0, tail], [w / 6, 0, tail]]])}
    ${side('From the left', (p) => -p[2], (p) => -p[1], [[[0, 0, nose], [0, 0, tail], [0, l * 0.2, tail]]])}
    <p class="small soft key"><span class="from" aria-hidden="true"></span>starts <span class="to" aria-hidden="true"></span>ends${take.shots.some((s) => s.kind === 'fixed') ? '. A still camera slides back as the aircraft passes it' : ''}</p></div>`;
}

// Asking for a new one ------------------------------------------------------------------------------
export function NewMove({ ed, ideas, i }) {
  const [base, setBase] = useState(null), [wish, setWish] = useState('');
  const shot = ed.scenario.shots[i], takes = ed.library.takes, known = !!takes[shot.take];
  const send = (e) => { e.preventDefault(); ideas.ask('take', wish, { base, shot: i, name: shot.name }); setBase(null); setWish(''); toTop(); };
  if (base === null) return html`<div class="row">${known && html`<button type="button" class="ai" disabled=${ideas.busy} onClick=${() => setBase(shot.take)}><${Icon} name="ai" />Make a variant of this one</button>`}
    <button type="button" class="ai" disabled=${ideas.busy} onClick=${() => setBase('')}><${Icon} name="plus" />Make a new camera move</button></div>`;
  return html`<form class="newmove stack" onSubmit=${send}><${Head} as="h3" icon="ai">${base ? 'A variant' : 'A new camera move'}<//>
    <${Pick} label="Start from" value=${base} options=${[['', 'Nothing, from scratch'], ...moveGroups(takes)]} set=${setBase} />
    <label class="f"><span>${base ? 'What should change?' : 'What should the camera do?'}</span><textarea value=${wish} placeholder=${base ? 'Lower, and it ends in front of the propeller' : 'Starts at the wing tip, then rises until the whole valley shows'} onInput=${(e) => setWish(e.target.value)}></textarea></label>
    <div class="row"><button class="go" disabled=${ideas.busy || (!base && !wish.trim())}><${Icon} name="ai" />Draw three</button><button type="button" onClick=${() => setBase(null)}><${Icon} name="close" />Cancel</button><${Usual} step="take" /></div></form>`;
}

// Testing it, then the pack ---------------------------------------------------------------------------
const DOING = { starting: 'Reaching the simulator', playing: 'Playing and recording it', ended: 'Finishing the recording' };

export function Tested({ ed, ideas, id, take, i }) {
  const [view, setView] = useState(null), [why, setWhy] = useState(''), [change, setChange] = useState(null), dead = useRef(false);
  const run = encodeURIComponent(ed.run), busy = view?.now, mine = busy?.take === id && busy.run === ed.run;
  const send = async (method, path, body) => { try { const v = await call(method, `${path}/${run}`, body); if (!dead.current) { setView(v); setWhy(''); } } catch (e) { if (!dead.current) setWhy(e.message); } };
  useEffect(() => () => { dead.current = true; }, []);
  useEffect(() => { send('GET', 'tryout'); }, [id, ed.library.moves]);
  useEffect(() => { if (!busy && !view?.pack.busy) return; const t = setTimeout(() => send('GET', 'tryout'), 1000); return () => clearTimeout(t); }, [view]);
  if (!view) return why && html`<p class="small bad" role="alert">${why}</p>`;
  const t = view.tests[id], packed = view.pack.packed[id], adding = view.pack.busy === id, played = t?.reason === 'finished' && t.clip, ok = played && t.ok === true;
  const start = () => send('POST', 'tryout', { do: 'start', take: id }), judge = (d) => send('POST', 'tryout', { do: d, take: id });
  const src = played && `/files/${encodeURIComponent(t.run)}/${t.clip.split('/').map(encodeURIComponent).join('/')}#t=${Math.max(0, (t.t0 ?? 0) - 0.5)},${t.t1 ?? ''}`;
  return html`<section class="tested stack" aria-label="Test and share this camera move"><${Head} as="h3" icon="video">Test it, then share it<//>
    ${why && html`<p class="small bad" role="alert">${why}</p>`}
    ${mine ? html`<p role="status"><b>${busy.stopping ? 'Stopping' : busy.doing === 'waiting' ? 'Waiting for the aircraft' : DOING[busy.doing]}</b> <span class="pulse" aria-hidden="true"></span></p>
        ${busy.doing === 'waiting' && html`<p class="small">${needs(take.when) || 'It plays anywhere.'} Fly it there yourself, or with the autopilot. It waits up to 5 minutes.</p>`}
        <p class="small soft">The screen with the simulator is recorded: keep other windows off it.</p>
        <div><button disabled=${busy.stopping} onClick=${() => send('POST', 'tryout', { do: 'stop' })}><${Icon} name="stop" />Stop</button></div>`
      : html`${!t && html`<p class="small soft">A new camera move is played in the simulator before it goes into Shot Director's pack. Load a flight, and have the aircraft ready. ${needs(take.when)}</p>`}
        ${t && !played && html`<p class="small bad withicon"><${Icon} name="alert" /><span>${t.why ?? 'It did not play to its end.'}</span></p>`}
        ${played && html`<video controls preload="metadata" src=${src}></video><p class="small soft">${t.filmed ? 'From this flight\'s own recording' : 'Recorded in the simulator'}${t.aircraft ? `, on the ${t.aircraft}` : ''}, from ${clock(t.t0 ?? 0)}.</p>`}
        ${played && t.ok === null && change === null && html`<div class="row"><button class="go" onClick=${() => judge('right')}><${Icon} name="check" />It looks right</button><button onClick=${() => setChange('')}><${Icon} name="ai" />Change it</button></div>`}
        ${played && t.ok !== null && html`<p class=${`small withicon ${ok ? 'good' : 'soft'}`} role="status"><${Icon} name=${ok ? 'done' : 'info'} /><span>${ok ? 'Tested, and you said it looks right.' : 'You asked for a change. This one stays out of the pack.'}</span></p>`}
        ${change !== null && html`<form class="stack" onSubmit=${(e) => { e.preventDefault(); judge('wrong'); ideas.ask('take', change, { base: id, shot: i, name: ed.scenario.shots[i].name }); setChange(null); toTop(); }}>
          <label class="f"><span>What should change?</span><textarea value=${change} onInput=${(e) => setChange(e.target.value)}></textarea></label>
          <div class="row"><button class="go" disabled=${!change.trim() || ideas.busy}><${Icon} name="ai" />Draw three</button><button type="button" onClick=${() => setChange(null)}><${Icon} name="close" />Cancel</button></div></form>`}
        <div class="row"><button class=${t ? '' : 'go'} disabled=${!!busy} onClick=${start}><${Icon} name=${t ? 'again' : 'play'} />${t ? 'Test it again' : 'Test it in the simulator'}</button>
          ${!packed?.url && html`<button class=${ok ? 'go' : ''} disabled=${!ok || adding || !!view.pack.missing} aria-describedby=${ok && !view.pack.missing ? null : 'pack-why'} onClick=${() => send('POST', 'pack', { take: id })}><${Icon} name="send" />${adding ? 'Adding it' : 'Add to the Shot Director pack'}</button>`}</div>
        ${busy && html`<p class="small soft">Another camera move is being tested.</p>`}
        ${!packed?.url && (view.pack.missing || !ok) && html`<p id="pack-why" class="small soft">${!ok ? 'It can go into the pack once it has played to its end here and you said it looks right.' : view.pack.missing}</p>`}
        ${adding && html`<p class="small soft" role="status">Checking it with Shot Director's own code, then opening a pull request.</p>`}
        ${packed?.error && !adding && html`<p class="small bad" role="alert">It was not added. ${packed.error}</p>`}
        ${packed?.url && html`<p class="small good withicon" role="status"><${Icon} name="done" /><span>In the pack's pull request. <a href=${packed.url} target="_blank" rel="noopener">Open it on GitHub</a></span></p>`}`}</section>`;
}
