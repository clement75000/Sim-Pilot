// Deleting what a flight made, from a little to all of it, and starting a flight again from scratch.
import { html, useEffect, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
import { Head, Icon, loadRuns } from './shell.mjs';
import { ft } from './words.mjs';

export const bytes = (n) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${ft(n / 1e6)} MB` : n > 0 ? `${ft(Math.max(1, n / 1e3))} kB` : 'empty');
const files = (n) => `${ft(n)} file${n === 1 ? '' : 's'}`;
const freed = (r) => `Deleted ${files(r.files)}, ${bytes(r.size)} freed.`;

/** What the flight's folder holds, asked for again after each change. */
function useOutputs(run, when) {
  const [data, setData] = useState(null), [why, setWhy] = useState('');
  const load = () => call('GET', `clean/${encodeURIComponent(run)}`).then((d) => { setData(d); setWhy(''); }, (e) => setWhy(e.message));
  useEffect(() => { load(); }, [run, when]);
  return [data, why, load];
}

function Stayed({ list }) {
  if (!list?.length) return null;
  return html`<div class="bad small"><p>${list.length === 1 ? 'One file' : `${list.length} files`} could not be deleted. A player or another program may have it open: close it, then try again.</p>
    <ul class="stayed">${list.map((p) => html`<li><code>${p || 'the folder itself'}</code></li>`)}</ul></div>`;
}

/** The Space tab: what the flight holds as one bar, groups to tick, the most important ones unticked, and a step to confirm. */
export function Cleanup({ run, look, when }) {
  const [data, why, load] = useOutputs(run, when), [on, setOn] = useState(null), [whole, setWhole] = useState(false);
  const [sure, setSure] = useState(false), [busy, setBusy] = useState(false), [done, setDone] = useState(null), [err, setErr] = useState('');
  useEffect(() => { if (data && on === null) setOn(data.groups.filter((g) => !g.keep && g.files).map((g) => g.key)); }, [data]);
  if (why) return html`<div class="cleanpage"><p class="bad">${why}</p></div>`;
  if (!data || on === null) return html`<div class="cleanpage"><p class="soft">Looking at the flight's files</p></div>`;
  const some = data.groups.filter((g) => g.files), chosen = whole ? some : some.filter((g) => on.includes(g.key));
  const total = some.reduce((a, g) => a + g.size, 0) + data.plan, size = chosen.reduce((a, g) => a + g.size, 0) + (whole ? data.plan : 0);
  const count = chosen.reduce((a, g) => a + g.files, 0) + (whole ? 1 : 0), stage = some.find((g) => g.key === 'stage');
  const preset = (keys) => { setOn(keys); setWhole(false); setSure(false); setDone(null); };
  const flip = (k) => { preset(on.includes(k) ? on.filter((x) => x !== k) : [...on, k]); };
  const go = async () => {
    setBusy(true);
    setErr('');
    try {
      const r = await call('POST', `clean/${encodeURIComponent(run)}`, whole ? { whole: true } : { groups: on });
      if (r.gone) { await loadRuns(); location.hash = '#/'; return; }
      setDone(r);
      setSure(false);
      await load();
      look?.();
    } catch (e) { setErr(e.message); setSure(false); }
    setBusy(false);
  };
  const locked = !!data.busy || busy;
  const parts = [...some.map((g) => [g.key, g.name, g.size, whole || on.includes(g.key)]), ...(data.plan ? [['plan', 'The plan', data.plan, whole]] : [])].filter((p) => p[2] > 0);
  return html`<div class="cleanpage stack">
    <section class="stack" aria-labelledby="clean-head">
    <div class="disk"><h2 id="clean-head">This flight holds ${bytes(total)}</h2>
      <p class="soft">${count ? html`Ticked: <b class="mag">${bytes(size)}</b> to delete, ${bytes(total - size)} stays.` : 'Nothing ticked yet: all of it stays.'}</p>
      ${total > 0 && html`<div class="bar" role="img" aria-label=${`${bytes(size)} of ${bytes(total)} ticked to delete`}>${parts.map(([k, n, b, gone]) => html`<span key=${k} title=${`${n}: ${bytes(b)}`} data-gone=${gone} style=${{ flexGrow: b }}></span>`)}</div>`}</div>
    <p class="small soft">Tick what to delete from the disk. What would need you or the simulator to make again is not ticked.</p>
    <div class="row" role="group" aria-label="Choose quickly">
      <button type="button" disabled=${locked} onClick=${() => preset(some.filter((g) => g.key === 'temp').map((g) => g.key))}>Temporary files only</button>
      <button type="button" disabled=${locked} onClick=${() => preset(some.filter((g) => !g.keep).map((g) => g.key))}>Working files</button>
      <button type="button" disabled=${locked} onClick=${() => preset(some.map((g) => g.key))}>All but the plan</button></div>
    <ul class="groups">${data.groups.map((g) => html`<li key=${g.key} data-empty=${!g.files}>
      <label class="f ck"><input type="checkbox" disabled=${locked || whole || !g.files} checked=${!!g.files && (whole || on.includes(g.key))} onChange=${() => flip(g.key)} />
        <span class="what"><span class="name"><b>${g.name}</b>${g.keep && g.files > 0 && html`<span class="badge">Important</span>`}</span><span class="small soft">${g.what}</span></span>
        <span class="size small">${g.files ? html`<b>${bytes(g.size)}</b><span class="soft">${files(g.files)}</span>` : html`<span class="soft">empty</span>`}</span></label></li>`)}
      <li class="wholeflight"><label class="f ck"><input type="checkbox" disabled=${locked} checked=${whole} onChange=${(e) => { setWhole(e.target.checked); setSure(false); setDone(null); }} />
        <span class="what"><span class="name"><b>The whole flight</b><span class="badge">Important</span></span><span class="small soft">All of the above, the plan (story, route and shots) too, and its folder. It leaves the list of flights.</span></span>
        <span class="size small"><b>${bytes(total)}</b></span></label></li></ul></section>
    ${data.busy && html`<p class="bad withicon small"><${Icon} name="alert" /><span>${data.busy}</span></p>`}
    ${stage && (whole || on.includes('stage')) && !data.finished && html`<p class="bad withicon small"><${Icon} name="alert" /><span>Finish has not run yet: your own flight, saved before filming, was not put back in the simulator. Without it, it can't be.</span></p>`}
    ${err && html`<p class="bad" role="alert">${err}</p>`}
    ${done && html`<div role="status" class="stack"><p class="good withicon"><${Icon} name="done" /><span>${freed(done)}</span></p><${Stayed} list=${done.stayed} /></div>`}
    ${!sure ? html`<div><button class="danger" disabled=${locked || !count} onClick=${() => { setSure(true); setDone(null); }}><${Icon} name="trash" />${whole ? 'Delete the whole flight' : count ? `Delete ${bytes(size)}` : 'Nothing chosen'}</button></div>`
      : html`<div class="confirm row" role="alertdialog" aria-labelledby="clean-sure"><p id="clean-sure"><b>${whole ? 'Delete the whole flight' : `Delete ${files(count)}, ${bytes(size)}`}?</b> This can't be undone.</p>
        <button class="danger" disabled=${busy} onClick=${go}><${Icon} name="trash" />${busy ? 'Deleting' : 'Yes, delete'}</button><button disabled=${busy} onClick=${() => setSure(false)}><${Icon} name="close" />Cancel</button></div>`}
  </div>`;
}

/** The flight from scratch: what it made goes, and the conversation, so the steps start again from Invent. */
export function Reset({ run, ed, flush, look, work }) {
  const [open, setOpen] = useState(false), [data, why, load] = useOutputs(run, open ? work?.turns.length : -1);
  const [plan, setPlan] = useState(true), [stage, setStage] = useState(true), [sure, setSure] = useState(false), [busy, setBusy] = useState(false);
  const [err, setErr] = useState(''), [done, setDone] = useState(null);
  const hasStage = !!data?.groups.find((g) => g.key === 'stage')?.files, locked = busy || !!data?.busy || !!work?.turns.at(-1)?.busy;
  const go = async () => {
    setBusy(true);
    setErr('');
    try {
      await flush();
      const r = await call('POST', `reset/${encodeURIComponent(run)}`, { keep: [plan && 'plan', hasStage && stage && 'stage'].filter(Boolean) });
      if (!plan) await ed.takeTheirs(); // the old plan stays one undo away
      setDone(r);
      setSure(false);
      loadRuns();
      look();
      load();
    } catch (e) { setErr(e.message); setSure(false); }
    setBusy(false);
  };
  return html`<details class="reset" open=${open} onToggle=${(e) => setOpen(e.target.open)}><summary class="withicon"><${Icon} name="again" />Start this flight again from scratch</summary><div class="stack">
    <p class="small">Every file this flight made is deleted, with the conversation with Claude, so the steps start again from Invent. The flights already filmed keep this one in their list, so Claude won't invent it again.</p>
    ${why && html`<p class="bad small">${why}</p>`}
    <label class="f ck"><input type="checkbox" checked=${plan} disabled=${locked} onChange=${(e) => { setPlan(e.target.checked); setSure(false); }} /><span>Keep the plan: story, route and shots</span></label>
    ${hasStage && html`<label class="f ck"><input type="checkbox" checked=${stage} disabled=${locked} onChange=${(e) => { setStage(e.target.checked); setSure(false); }} /><span>Keep your own flight, saved before filming${data.finished ? '' : ': Finish has not put it back yet'}</span></label>`}
    ${data?.busy && html`<p class="bad withicon small"><${Icon} name="alert" /><span>${data.busy}</span></p>`}
    ${err && html`<p class="bad" role="alert">${err}</p>`}
    ${done && html`<div role="status" class="stack"><p class="good withicon"><${Icon} name="done" /><span>The flight starts again. ${freed(done)}${plan ? '' : ' Undo brings the plan back.'}</span></p><${Stayed} list=${done.stayed} /></div>`}
    ${!sure ? html`<div><button class="danger" disabled=${locked || !data} onClick=${() => { setSure(true); setDone(null); }}><${Icon} name="again" />Start again</button></div>`
      : html`<div class="confirm row" role="alertdialog" aria-labelledby="reset-sure"><p id="reset-sure"><b>Delete everything this flight made${plan ? '' : ', and its plan'}?</b> This can't be undone.</p>
        <button class="danger" disabled=${busy} onClick=${go}><${Icon} name="again" />${busy ? 'Starting again' : 'Yes, start again'}</button><button disabled=${busy} onClick=${() => setSure(false)}><${Icon} name="close" />Cancel</button></div>`}
  </div></details>`;
}

// Each part of the plan, and how it looks when empty (as a new flight has it). Other keys of scenario.json stay.
const PARTS = [
  ['story', 'Story', 'Question, answer, premise, hook, beats and Shorts', (s, beats) => {
    Object.assign(s, { premise: '', hook: '', shorts: [] });
    s.story = { question: '', answer: '', beats: beats.map((b) => ({ beat: b, viewer: '', shots: [] })) };
  }],
  ['scene', 'Scene', 'Aircraft, place, date, time, weather and start', (s, beats, axes) => {
    Object.assign(s, { title: '', aircraft: 'c172', place: { name: '' }, axes: Object.fromEntries(axes.map((a) => [a, ''])),
      date: new Date().toISOString().slice(0, 10), time: '17:00', start: { at: 'runway', airport: '', runway: '' } });
    delete s.weather;
  }],
  ['route', 'Route', 'Every leg and waypoint', (s) => { s.legs = []; }],
  ['shots', 'Shots', 'Every shot, and where the story, Shorts and sounds use them', (s) => {
    s.shots = [];
    for (const b of s.story?.beats ?? []) b.shots = [];
    for (const x of Array.isArray(s.shorts) ? s.shorts : []) if (x && typeof x === 'object') x.shots = [];
    for (const x of Array.isArray(s.sounds) ? s.sounds : []) if (x && typeof x === 'object' && x.use) x.use = [];
  }],
  ['sounds', 'Sounds', 'What to find in the Audio Library, and the files chosen. The files stay', (s) => { delete s.sounds; }],
];

/** The plan back to empty, part by part. Files and the conversation stay; undo brings it back. */
export function ClearPlan({ ed, busy }) {
  const [on, setOn] = useState(PARTS.map((p) => p[0])), [sure, setSure] = useState(false), [done, setDone] = useState(false);
  const flip = (k) => { setOn(on.includes(k) ? on.filter((x) => x !== k) : [...on, k]); setSure(false); setDone(false); };
  const go = () => {
    ed.edit((s) => { for (const [k, , , clear] of PARTS) if (on.includes(k)) clear(s, ed.library.beats, ed.library.axes); });
    setSure(false);
    setDone(true);
  };
  return html`<details class="reset"><summary class="withicon"><${Icon} name="route" />Clear the flight plan</summary><div class="stack">
    <p class="small">The parts ticked go back to empty, as in a new flight. Files and the conversation stay. Undo brings the plan back.</p>
    <div>${PARTS.map(([k, name, what]) => html`<label class="f ck" key=${k}><input type="checkbox" checked=${on.includes(k)} disabled=${busy} onChange=${() => flip(k)} /><span><b>${name}</b> <span class="small soft">${what}</span></span></label>`)}</div>
    ${busy && html`<p class="small soft">Wait until Claude is done: it may be changing the plan.</p>`}
    ${done && html`<p class="good withicon small" role="status"><${Icon} name="done" /><span>Cleared. Undo brings it back.</span></p>`}
    ${!sure ? html`<div><button class="danger" disabled=${busy || !on.length} onClick=${() => { setSure(true); setDone(false); }}><${Icon} name="route" />Clear ${on.length === PARTS.length ? 'the whole plan' : `${on.length} part${on.length === 1 ? '' : 's'}`}</button></div>`
      : html`<div class="confirm row" role="alertdialog" aria-labelledby="clear-sure"><p id="clear-sure"><b>Clear ${PARTS.filter((p) => on.includes(p[0])).map((p) => p[1].toLowerCase()).join(', ')}?</b></p>
        <button class="danger" onClick=${go}><${Icon} name="route" />Yes, clear</button><button onClick=${() => setSure(false)}><${Icon} name="close" />Cancel</button></div>`}
  </div></details>`;
}
