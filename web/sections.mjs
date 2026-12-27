// The four sections under the timeline: story, scene, flight, shots.
import { html, useState } from './vendor/preact-htm.mjs';
import { call, filmStatus, freeName, removeShot, renameShot, renameWaypoint, reorder, setBeat, TAKEN } from './editor.mjs';
import { Ask } from './ideas.mjs';
import { MapView } from './map.mjs';
import { View3D } from './view3d.mjs';
import { Drawing, NewMove, Tested } from './take.mjs';
import { Num, Pick, put, Text, Tick } from './parts.mjs';
import { BEATS, clock, cueName, LEGS, legName, moveGroups, needs, title } from './words.mjs';
import { Head, Icon, Segments, setPref, useMedia, usePrefs } from './shell.mjs';

// Story ---------------------------------------------------------------------------------------------
const AXES = { terrain: 'alps, fjord, desert', light: 'golden hour, dawn, moonlight', weather: 'scattered cloud, mist', story: 'an escape, an arrival', season: 'autumn' };

export function Story({ ed, select, ideas }) {
  const sc = ed.scenario, st = sc.story ?? {}, names = sc.shots.map((s) => s.name), used = (st.beats ?? []).flatMap((b) => b.shots ?? []);
  const story = (k) => (v) => ed.edit((s) => { (s.story ??= {})[k] = v; }, `story-${k}`);
  return html`<div class="body"><div class="stack">
      <${Head} icon="story">The story<//>
      <div class="row"><${Ask} ideas=${ideas} kind="story">Suggest three stories<//><${Ask} ideas=${ideas} kind="sharpen" disabled=${!st.question}>Sharpen this one<//></div>
      <${Text} label="What does the viewer want to find out?" value=${st.question} set=${story('question')} area />
      <${Text} label="What do they get at the end?" value=${st.answer} set=${story('answer')} area />
      ${ed.library.beats.map((k) => {
        const b = (st.beats ?? []).find((x) => x.beat === k) ?? { shots: [] };
        const free = names.filter((n) => n && !used.includes(n));
        return html`<div class="beat" key=${k}><${Head} as="h3" icon="flag">${BEATS[k][0]}<//>
          <${Text} label=${BEATS[k][1]} value=${b.viewer} placeholder="What the viewer learns or feels" set=${(v) => ed.edit((s) => {
            s.story ??= {}; s.story.beats ??= [];
            let x = s.story.beats.find((y) => y.beat === k);
            if (!x) { x = { beat: k, viewer: '', shots: [] }; s.story.beats.push(x); s.story.beats.sort((a, c) => ed.library.beats.indexOf(a.beat) - ed.library.beats.indexOf(c.beat)); }
            x.viewer = v;
          }, `beat-${k}`)} />
          <div class="chips">${(b.shots ?? []).map((n) => html`<button onClick=${() => select({ kind: 'shot', i: names.indexOf(n) }, true)} disabled=${!names.includes(n)}><${Icon} name="camera" />${n}</button>`)}
            ${free.length > 0 && html`<select aria-label=${`Add a shot to ${BEATS[k][0]}`} value="" onChange=${(e) => { const n = e.target.value; e.target.value = ''; if (n) ed.edit((s) => setBeat(s, n, k, ed.library.beats)); }}><option value="">Add a shot</option>${free.map((n) => html`<option value=${n}>${n}</option>`)}</select>`}
            ${!names.length && html`<span class="small soft">Its shots go here once the film has some.</span>`}</div></div>`;
      })}</div>
    <div class="stack"><${Head} icon="video">The film<//>
      <${Text} label="Premise, in a sentence" value=${sc.premise} set=${(v) => ed.edit((s) => { s.premise = v; }, 'premise')} area />
      <${Text} label="Hook: what the first 3 seconds show" value=${typeof sc.hook === 'string' || !sc.hook ? sc.hook : JSON.stringify(sc.hook)} set=${(v) => ed.edit((s) => { s.hook = v; }, 'hook')} />
      <${Head} icon="cut">Shorts<//><p class="small soft">At least two. Each is a small story of its own, not a slice of the film.</p>
      ${(sc.shorts ?? []).map((x, i) => {
        const text = typeof x === 'string', set = (k) => (v) => ed.edit((s) => { if (text) s.shorts[i] = v; else s.shorts[i][k] = v; }, `short-${i}-${k}`);
        return html`<div class="beat" key=${i}><div class="row"><${Head} as="h3" icon="video">Short ${i + 1}<//><button class="quiet push" onClick=${() => ed.edit((s) => s.shorts.splice(i, 1))}><${Icon} name="trash" />Remove</button></div>
          <${Text} label="Question" value=${text ? x : x.question} set=${set('question')} />
          ${!text && html`<${Text} label="Answer" value=${x.answer} set=${set('answer')} />
          <div class="chips">${(x.shots ?? []).map((n) => html`<button title="Take it out of this Short" aria-label=${`Take ${n} out of this Short`} onClick=${() => ed.edit((s) => { s.shorts[i].shots = s.shorts[i].shots.filter((m) => m !== n); })}><${Icon} name="camera" />${n}<${Icon} name="close" /></button>`)}
            ${names.some((n) => !(x.shots ?? []).includes(n)) && html`<select aria-label=${`Add a shot to Short ${i + 1}`} value="" onChange=${(e) => { const n = e.target.value; e.target.value = ''; if (n) ed.edit((s) => { (s.shorts[i].shots ??= []).push(n); }); }}><option value="">Add a shot</option>${names.filter((n) => !(x.shots ?? []).includes(n)).map((n) => html`<option value=${n}>${n}</option>`)}</select>`}</div>`}</div>`;
      })}
      <div><button onClick=${() => ed.edit((s) => { (s.shorts ??= []).push({ question: '', answer: '', shots: [] }); })}><${Icon} name="plus" />Add a Short</button></div>
      <${Head} icon="ai">What makes it different<//><p class="small soft">A scenario must differ from the last ones filmed, so say what this one is.</p>
      <div class="grid2">${ed.library.axes.map((a) => html`<${Text} key=${a} label=${title(a)} value=${sc.axes?.[a]} placeholder=${AXES[a]} set=${(v) => ed.edit((s) => { (s.axes ??= {})[a] = v; }, `axis-${a}`)} />`)}</div>
    </div></div>`;
}

// Scene ---------------------------------------------------------------------------------------------
function AirportButton({ ed, icao }) {
  const [state, setState] = useState(null);
  const get = async () => { setState('busy'); try { await call('POST', 'airport', { icao }); setState('done'); ed.assess(); } catch (e) { setState(e.message); } };
  return html`<div class="row"><button disabled=${!icao || state === 'busy'} onClick=${get}><${Icon} name="get" />${state === 'busy' ? 'Asking the simulator' : `Get ${icao || 'the airport'} from the simulator`}</button>
    ${state === 'done' ? html`<span class="small good withicon" role="status"><${Icon} name="done" />Got it. It is kept for next time.</span>` : state && state !== 'busy' ? html`<span class="small bad" role="status">${state}</span>` : ''}</div>`;
}

export function Scene({ ed, ideas }) {
  const sc = ed.scenario, lib = ed.library, start = sc.start ?? {}, w = sc.weather, place = sc.place ?? {};
  const [q, setQ] = useState(''), [found, setFound] = useState(null), [why, setWhy] = useState('');
  const set = (k) => (v) => ed.edit((s) => put(s, k, v), k);
  const at = (o, k) => (v) => ed.edit((s) => put((s[o] ??= {}), k, v), `${o}-${k}`);
  const search = async (e) => { e.preventDefault(); setWhy(''); if (!q.trim()) return; try { const r = await call('GET', `places?q=${encodeURIComponent(q)}`); setFound(r.places); if (!r.places.length) setWhy('Nothing was found. Try the nearest town.'); } catch (x) { setFound(null); setWhy(x.message); } };
  const profile = lib.profiles.find((p) => p.id === sc.aircraft);
  const titles = [...new Set([...(profile?.titles ?? []), ...lib.installed])];
  const wx = (f, key) => ed.edit((s) => f(s.weather), key);
  return html`<div class="body"><div class="stack">
      <${Head} icon="pin">Place<//>
      <form class="row" onSubmit=${search}><input style=${{ flex: '1 1 200px' }} aria-label="Town, valley or airport" placeholder="Town, valley or airport" value=${q} onInput=${(e) => setQ(e.target.value)} /><button><${Icon} name="search" />Find</button></form>
      ${why && html`<p class="small bad" role="status">${why}</p>`}
      ${found?.length > 0 && html`<div class="found">${found.map((p) => html`<button onClick=${() => { ed.edit((s) => { Object.assign((s.place ??= {}), { name: p.name, lat: +p.lat.toFixed(5), lon: +p.lon.toFixed(5) }); }); setFound(null); setQ(''); }}><${Icon} name="pin" />${p.name}<span class="small soft">${p.where}</span></button>`)}</div>`}
      <${Text} label="Name" value=${place.name} set=${at('place', 'name')} />
      <div class="grid2"><${Num} label="Latitude" value=${place.lat} min=${-85} max=${85} set=${at('place', 'lat')} /><${Num} label="Longitude" value=${place.lon} min=${-180} max=${180} set=${at('place', 'lon')} /></div>
      <${Head} icon="plane">Aircraft<//>
      <${Pick} label="Profile, how it is flown" value=${sc.aircraft} set=${(v) => ed.edit((s) => { s.aircraft = v; const t = lib.profiles.find((p) => p.id === v)?.titles[0]; if (t) s.title = t; for (const x of s.shots) if (x.head) x.head.aircraft = v; })} options=${lib.profiles.map((p) => [p.id, p.name])} />
      <${Text} label="Title in the simulator, which sets the livery" value=${sc.title} set=${(v) => ed.edit((s) => { s.title = v; }, 'title')} list="titles" hint=${lib.installed.length ? '' : 'The installed aircraft were not found on this computer.'} />
      <datalist id="titles">${titles.map((t) => html`<option value=${t} />`)}</datalist>
    </div>
    <div class="stack"><div class="row"><${Ask} ideas=${ideas} kind="scene">Suggest light and weather<//></div><${Head} icon="takeoff">Start<//>
      <${Pick} label="Where it starts" value=${start.at} options=${[['runway', 'On the runway'], ['parking', 'On a stand'], ['final', 'On final'], ['air', 'In the air']]} set=${(v) => ed.edit((s) => {
        const o = s.start ?? {}, port = { airport: o.airport ?? '' };
        s.start = v === 'runway' ? { at: v, ...port, runway: o.runway ?? '' } : v === 'parking' ? { at: v, ...port, index: o.index ?? 0 }
          : v === 'final' ? { at: v, ...port, runway: o.runway ?? '', metres: 6000, kt: 80 } : { at: v, lat: s.place?.lat, lon: s.place?.lon, alt_ft: 5000, heading: 0, kt: profile?.cruise ?? 100 };
      })} />
      ${start.at === 'air' ? html`<div class="grid3"><${Num} label="Latitude" value=${start.lat} min=${-85} max=${85} set=${at('start', 'lat')} /><${Num} label="Longitude" value=${start.lon} min=${-180} max=${180} set=${at('start', 'lon')} />
          <${Num} label="Height, ft" value=${start.alt_ft} min=${0} max=${40000} set=${at('start', 'alt_ft')} /><${Num} label="Heading, true" value=${start.heading} min=${0} max=${360} set=${at('start', 'heading')} /><${Num} label="Speed, kt" value=${start.kt} min=${30} max=${400} set=${at('start', 'kt')} /></div>`
        : html`<div class="grid3"><${Text} label="Airport code" value=${start.airport} set=${(v) => ed.edit((s) => { s.start.airport = v.toUpperCase().trim(); }, 'icao')} placeholder="LOWI" />
          ${start.at === 'parking' ? html`<${Num} label="Stand, by index" value=${start.index} min=${0} max=${2000} step="1" set=${at('start', 'index')} />` : html`<${Text} label="Runway" value=${start.runway} set=${(v) => ed.edit((s) => { s.start.runway = v.toUpperCase().trim(); }, 'rwy')} placeholder="26" />`}
          ${start.at === 'final' && html`<${Num} label="Distance, m" value=${start.metres} min=${1000} max=${30000} set=${at('start', 'metres')} />`}</div>
          <${AirportButton} ed=${ed} icao=${start.airport} />`}
      <div class="grid2"><label class="f"><span>Date, for the season and sun</span><input type="date" value=${sc.date} onInput=${(e) => e.target.value && set('date')(e.target.value)} /></label>
        <label class="f"><span>Local time</span><input type="time" value=${sc.time} onInput=${(e) => e.target.value && set('time')(e.target.value)} /></label></div>
      <${Head} icon="cloud">Weather<//>
      <${Tick} label="Set the weather. Otherwise it is the live weather of the day." value=${!!w} set=${(on) => ed.edit((s) => { if (on) s.weather = { clouds: [{ bottom_m: 2500, top_m: 3200, cover: 0.3, density: 0.8 }], wind: { from: 250, kt: 5 }, temp_c: 15, haze: 1 }; else delete s.weather; })} />
      ${w && html`<div class="grid3"><${Num} label="Wind from, °" value=${w.wind?.from ?? 0} min=${0} max=${360} set=${(v) => wx((x) => { x.wind = { kt: 0, ...x.wind, from: v }; }, 'wf')} /><${Num} label="Wind, kt" value=${w.wind?.kt ?? 0} min=${0} max=${60} set=${(v) => wx((x) => { x.wind = { from: 0, ...x.wind, kt: v }; }, 'wk')} />
          <${Num} label="Temperature, °C" value=${w.temp_c} min=${-60} max=${50} empty set=${(v) => wx((x) => put(x, 'temp_c', v), 'tc')} /><${Num} label="Haze" value=${w.haze} min=${0} max=${20} step="0.1" empty set=${(v) => wx((x) => put(x, 'haze', v), 'hz')} />
          <${Num} label="Rain, mm/h" value=${w.rain} min=${0} max=${30} empty set=${(v) => wx((x) => put(x, 'rain', v), 'rn')} /><${Num} label="Snow on the ground, m" value=${w.snow_m} min=${0} max=${1} step="0.01" empty set=${(v) => wx((x) => put(x, 'snow_m', v), 'sn')} /></div>
        ${(w.clouds ?? []).map((c, i) => html`<div class="beat" key=${i}><div class="row"><${Head} as="h3" icon="cloud">Cloud layer ${i + 1}<//><button class="quiet push" onClick=${() => wx((x) => x.clouds.splice(i, 1))}><${Icon} name="trash" />Remove</button></div>
          <div class="grid3"><${Num} label="Base, m" value=${c.bottom_m} min=${0} max=${15000} set=${(v) => wx((x) => { x.clouds[i].bottom_m = v; }, `cb${i}`)} /><${Num} label="Top, m" value=${c.top_m} min=${0} max=${18000} set=${(v) => wx((x) => { x.clouds[i].top_m = v; }, `ct${i}`)} />
          <${Num} label="Cover, %" value=${Math.round(c.cover * 100)} min=${0} max=${100} set=${(v) => wx((x) => { x.clouds[i].cover = v / 100; }, `cc${i}`)} /></div></div>`)}
        ${(w.clouds ?? []).length < 3 && html`<div><button onClick=${() => wx((x) => { (x.clouds ??= []).push({ bottom_m: 4000, top_m: 4600, cover: 0.2, density: 0.8 }); })}><${Icon} name="plus" />Add a cloud layer</button></div>`}`}
    </div></div>`;
}

// Flight --------------------------------------------------------------------------------------------
// The Flight tab shows the legs, the map, or both. Kept apart for narrow and wide screens, where both mean different layouts.
const VIEWS = [['list', 'List', 'list'], ['both', 'Both', 'columns'], ['map', 'Map', 'map']];
function useFlightView() {
  const prefs = usePrefs(), narrow = useMedia('(max-width: 1000px)'), key = narrow ? 'flightNarrow' : 'flightWide';
  return [prefs[key] ?? (narrow ? 'list' : 'both'), (v) => setPref(key, v), narrow];
}

/** Under the map alone: what is selected on it, its height and speed when it is a waypoint, and the way back to the list. */
function Picked({ ed, sel, toList }) {
  const l = sel?.kind === 'leg' && ed.scenario.legs[sel.i];
  if (!l) return html`<p class="picked small soft">Tap a waypoint or an orbit to see it here.</p>`;
  const p = sel.p !== undefined && l.points?.[sel.p], at = `${sel.i}.${sel.p}`;
  return html`<div class="picked"><div class="row"><b>${p ? p.name ?? `Waypoint ${sel.p + 1}` : legName(l)}</b>${p && html`<span class="small soft">${legName(l)}</span>`}
      <button class="quiet push" onClick=${toList}><${Icon} name="list" />Edit in the list</button></div>
    ${p && html`<div class="grid2"><${Num} key=${`h${at}`} label="Height, ft" value=${p.alt_ft} min=${0} max=${40000} step="50" empty set=${(v) => ed.edit((s) => put(s.legs[sel.i].points[sel.p], 'alt_ft', v), `wa${at}`)} />
      <${Num} key=${`k${at}`} label="Speed, kt" value=${p.kt} min=${30} max=${400} empty placeholder="profile" set=${(v) => ed.edit((s) => put(s.legs[sel.i].points[sel.p], 'kt', v), `wk${at}`)} /></div>`}</div>`;
}

/** Beside the large view: what is selected, or else what is left to fix. */
function Beside({ ed, real, sel, select, ideas, toList, toShots, preview, near }) {
  const r = ed.result, l = sel?.kind === 'leg' && ed.scenario.legs[sel.i], s = sel?.kind === 'shot' && ed.scenario.shots[sel.i];
  const at = s ? `shots[${sel.i}]` : l ? `legs[${sel.i}]${sel.p === undefined ? '' : `.points[${sel.p}]`}` : null;
  const all = (r?.problems ?? []).filter((p) => /^(legs|shots)\[/.test(p.at)), here = at ? all.filter((p) => p.at === at) : all, others = (r?.problems.length ?? 0) - all.length;
  const p = l && sel.p !== undefined && l.points?.[sel.p], key = `${sel?.i}.${sel?.p}`, t = s && r?.shots?.[sel.i];
  const pick = (q) => { const m = /^(legs|shots)\[(\d+)\](?:\.points\[(\d+)\])?/.exec(q.at); select(m[1] === 'shots' ? { kind: 'shot', i: +m[2] } : { kind: 'leg', i: +m[2], ...(m[3] && { p: +m[3] }) }); };
  const set = (k) => (v) => real.edit((x) => put(x.legs[sel.i].points[sel.p], k, v), `b${k}${key}`);
  const fix = !preview && here.length > 0 && html`<div><${Ask} ideas=${ideas} kind="fix">${r.problems.length > 1 ? `Fix all ${r.problems.length} problems` : 'Fix it'} with Claude<//></div>`;
  if (!l && !s) return html`<${Head} icon=${all.length ? 'alert' : 'done'}>${!r ? 'Working out the flight' : all.length ? `${all.length} to fix on the route` : 'Nothing left to fix on the route'}<//>
    ${all.length > 0 && html`<ul class="tofix">${all.map((q) => html`<li><button onClick=${() => pick(q)}><${Icon} name="alert" /><span>${q.message}</span></button></li>`)}</ul>`}${fix}
    <p class="small soft">Choose a waypoint in the picture, or a shot on the timeline, to see it here.</p>
    ${others > 0 && html`<p class="small soft">${others} more to fix in other parts of the plan.</p>`}
    ${r?.notes.length > 0 && html`<details><summary class="withicon"><${Icon} name="info" />${r.notes.length} thing${r.notes.length === 1 ? '' : 's'} to know</summary><ul class="know small">${r.notes.map((n) => html`<li>${n.message}</li>`)}</ul></details>`}`;
  return html`<div class="row"><${Head} icon=${s ? (s.head ? 'seat' : 'camera') : p ? 'pin' : 'route'}>${s ? s.name : p ? p.name ?? `Waypoint ${sel.p + 1}` : legName(l)}<//><button class="iconbtn push" aria-label="Back to what is left to fix" title="Back to what is left to fix" onClick=${() => select(null)}><${Icon} name="close" /></button></div>
    ${here.map((q) => html`<p class="bad withicon"><${Icon} name="alert" /><span>${q.message}</span></p>`)}
    ${p && !preview && html`<div class="grid2"><${Num} key=${`h${key}`} label="Height, ft" value=${p.alt_ft} min=${0} max=${40000} step="50" empty set=${set('alt_ft')} /><${Num} key=${`k${key}`} label="Speed, kt" value=${p.kt} min=${30} max=${400} empty placeholder="profile" set=${set('kt')} /></div>`}
    ${s && html`<p>${s.head ? 'From the pilot\'s seat' : real.library.takes[s.take]?.title ?? s.take ?? 'No camera move yet'}</p>${t?.t0 != null && html`<p class="small soft">About ${clock(t.t0)} to ${clock(t.t1)} into the flight.</p>`}
      ${near && html`<div><button onClick=${near}><${Icon} name="fit" />Go close to it</button></div>`}<p class="small soft">The small picture is an estimate, with a small aircraft and an ordinary lens.</p>`}
    ${fix}${!preview && html`<div><button onClick=${s ? toShots : toList}><${Icon} name=${s ? 'camera' : 'list'} />${s ? 'Open in Shots' : 'Edit in the list'}</button></div>`}`;
}

export function Flight({ ed, sel, select, ideas, large }) {
  const [view, setView, narrow] = useFlightView(), prefs = usePrefs();
  const sc = ed.scenario, on = sel?.kind === 'leg' ? sel.i : -1, here = { airport: sc.start?.airport ?? '', runway: sc.start?.runway ?? '' };
  const cruise = ed.library.profiles.find((p) => p.id === sc.aircraft)?.cruise ?? 100;
  const lastSample = ed.result?.samples?.at(-1);
  const near = { lat: lastSample?.lat ?? sc.place?.lat, lon: lastSample?.lon ?? sc.place?.lon };
  const fresh = { taxi: () => ({ do: 'taxi', airport: here.airport, to: here.runway || 'parking' }), takeoff: () => ({ do: 'takeoff', ...here }), route: () => ({ do: 'route', points: [] }),
    circuit: () => ({ do: 'circuit', ...here, side: 'left' }), hold: () => ({ do: 'hold', sec: 60 }), orbit: () => ({ do: 'orbit', ...near, radius_m: 900, kt: cruise, turns: 1, dir: 'left' }), land: () => ({ do: 'land', ...here, stop: true }) };
  const add = (k) => { ed.edit((s) => s.legs.push(fresh[k]())); select({ kind: 'leg', i: ed.scenario.legs.length - 1 }); };
  const edit = (i, k) => (v) => ed.edit((s) => put(s.legs[i], k, v), `leg${i}-${k}`);
  const code = (i, k) => (v) => ed.edit((s) => { s.legs[i][k] = v.toUpperCase().trim(); }, `leg${i}-${k}`);
  const shift = (i, d) => { ed.edit((s) => { const [l] = s.legs.splice(i, 1); s.legs.splice(i + d, 0, l); }); select({ kind: 'leg', i: i + d }); };
  const route = sc.legs[on]?.do === 'route' ? on : sc.legs.findLastIndex((l) => l.do === 'route');
  const addPoint = (lat, lon) => {
    let i = route;
    const pts = sc.legs.flatMap((l) => (l.do === 'route' ? l.points ?? [] : [])), floor = ed.result?.samples?.[0]?.ground_ft ?? 0;
    const height = pts.at(-1)?.alt_ft ?? Math.round((floor + 2000) / 100) * 100;
    ed.edit((s) => {
      if (i < 0) { const land = s.legs.findIndex((l) => l.do === 'land' || l.do === 'circuit'); i = land < 0 ? s.legs.length : land; s.legs.splice(i, 0, { do: 'route', points: [] }); }
      (s.legs[i].points ??= []).push({ lat, lon, alt_ft: height, kt: cruise, name: freeName(pts.map((p) => p.name), 'point') });
    });
    select({ kind: 'leg', i, p: ed.scenario.legs[i].points.length - 1 });
  };
  const airport = (l, i) => html`<${Text} label="Airport code" value=${l.airport} set=${code(i, 'airport')} />`;
  const rwy = (l, i) => html`<${Text} label="Runway" value=${l.runway} set=${code(i, 'runway')} />`;
  const speed = (l, i) => html`<${Num} label="Speed, kt" value=${l.kt} min=${l.do === 'taxi' ? 3 : 30} max=${400} empty placeholder="profile" set=${edit(i, 'kt')} />`;
  const height = (l, i) => html`<${Num} label="Height, ft" value=${l.alt_ft} min=${0} max=${40000} empty placeholder="as it is" set=${edit(i, 'alt_ft')} />`;
  const fields = (l, i) => ({
    taxi: () => html`<div class="grid3">${airport(l, i)}<${Pick} label="Destination" value=${l.to === 'parking' ? 'parking' : 'runway'} options=${[['runway', 'A runway'], ['parking', 'A stand']]} set=${(v) => ed.edit((s) => { if (v === 'parking') Object.assign(s.legs[i], { to: v, index: 0 }); else { s.legs[i].to = here.runway; delete s.legs[i].index; } })} />
      ${l.to === 'parking' ? html`<${Num} label="Stand, by index" value=${l.index} min=${0} max=${2000} step="1" set=${edit(i, 'index')} />` : html`<${Text} label="Runway" value=${l.to} set=${code(i, 'to')} />`}</div>`,
    takeoff: () => html`<div class="grid3">${airport(l, i)}${rwy(l, i)}<${Num} label="Ends at, ft above" value=${l.to_ft} min=${100} max=${5000} empty placeholder="500" set=${edit(i, 'to_ft')} /></div>`,
    circuit: () => html`<div class="grid3">${airport(l, i)}${rwy(l, i)}<${Pick} label="Turns" value=${l.side ?? 'left'} options=${[['left', 'Left'], ['right', 'Right']]} set=${edit(i, 'side')} /></div>`,
    hold: () => html`<div class="grid2"><${Num} label="Seconds" value=${l.sec} min=${1} max=${7200} set=${edit(i, 'sec')} /><${Num} label="Heading, true" value=${l.heading} min=${0} max=${360} empty placeholder="as it is" set=${edit(i, 'heading')} />${height(l, i)}${speed(l, i)}</div>`,
    orbit: () => html`<div class="grid3"><${Num} label="Latitude" value=${l.lat} min=${-85} max=${85} set=${edit(i, 'lat')} /><${Num} label="Longitude" value=${l.lon} min=${-180} max=${180} set=${edit(i, 'lon')} /><${Num} label="Radius, m" value=${l.radius_m} min=${200} max=${50000} set=${edit(i, 'radius_m')} />
      ${height(l, i)}${speed(l, i)}<${Num} label="Turns" value=${l.turns} min=${0.1} max=${20} empty placeholder="1" set=${edit(i, 'turns')} /><${Pick} label="Direction" value=${l.dir ?? 'left'} options=${[['left', 'Left'], ['right', 'Right']]} set=${edit(i, 'dir')} /></div>`,
    land: () => html`<div class="grid3">${airport(l, i)}${rwy(l, i)}<${Num} label="Final, m" value=${l.final_m} min=${1500} max=${20000} empty placeholder="profile" set=${edit(i, 'final_m')} /></div><${Tick} label="Stop on the runway. Otherwise it slows to taxi speed." value=${l.stop ?? true} set=${edit(i, 'stop')} />`,
    route: () => html`<ol class="wps">${(l.points ?? []).map((p, n) => html`<li key=${n} data-on=${sel?.p === n} onFocusIn=${() => sel?.p !== n && select({ kind: 'leg', i, p: n })}>
        <${Text} label="Name" value=${p.name} set=${(v) => ed.edit((s) => renameWaypoint(s, i, n, v), `wn${i}.${n}`)} /><${Num} label="Height, ft" value=${p.alt_ft} min=${0} max=${40000} step="50" empty set=${(v) => ed.edit((s) => put(s.legs[i].points[n], 'alt_ft', v), `wa${i}.${n}`)} />
        <${Num} label="Speed, kt" value=${p.kt} min=${30} max=${400} empty placeholder="profile" set=${(v) => ed.edit((s) => put(s.legs[i].points[n], 'kt', v), `wk${i}.${n}`)} /><button class="iconbtn" aria-label=${`Remove ${p.name ?? n}`} title="Remove" onClick=${() => ed.edit((s) => s.legs[i].points.splice(n, 1))}><${Icon} name="trash" /></button>
        <details><summary class="withicon"><${Icon} name="pin" />Position</summary><div class="grid2"><${Num} label="Latitude" value=${p.lat} min=${-85} max=${85} set=${(v) => ed.edit((s) => { s.legs[i].points[n].lat = v; }, `wl${i}.${n}`)} /><${Num} label="Longitude" value=${p.lon} min=${-180} max=${180} set=${(v) => ed.edit((s) => { s.legs[i].points[n].lon = v; }, `wo${i}.${n}`)} /></div></details></li>`)}</ol>
      <div class="row"><button disabled=${!Number.isFinite(near.lat)} onClick=${() => { const p = l.points?.at(-1) ?? near; addPoint(+(p.lat + 0.03).toFixed(5), p.lon); }}><${Icon} name="plus" />Add a waypoint</button><span class="small soft">Or click it on the map.</span></div>`,
  })[l.do]?.();
  const deep = large?.deep || prefs.pane === '3d', lead = html`<${Segments} label="Map or 3D" value=${deep ? '3d' : 'map'} options=${[['map', 'Map'], ['3d', '3D']]} set=${(v) => { large?.flat(); setPref('pane', v); }} />`;
  // The large view takes the place of the list, the plan's problems and the conversation until it is closed.
  const corner = html`<button class="sizebtn" title=${large?.on ? 'Close the large view (Esc)' : 'Enlarge'} onClick=${() => large.toggle()}><${Icon} name=${large?.on ? 'windowed' : 'fullscreen'} /><span class=${large?.on ? '' : 'more'}>${large?.on ? 'Close' : 'Enlarge'}</span></button>`;
  if (large?.on) {
    const seen = large.shown;
    return html`<div class="large"><div class="largeview">${deep ? html`<${View3D} ed=${seen} sel=${sel} select=${select} lead=${lead} corner=${corner} big close=${large.close} setClose=${large.setClose} />` : html`<${MapView} ed=${seen} sel=${sel} select=${select} addPoint=${addPoint} legIndex=${route < 0 ? null : route} lead=${lead} corner=${corner} />`}</div>
      ${large.strip}<aside class="largeside" aria-label="What is selected">${large.ideas}<${Beside} ed=${seen} real=${ed} sel=${sel} select=${select} ideas=${ideas} toList=${() => { setView(narrow ? 'list' : 'both'); large.toggle(true); }} toShots=${large.toShots} preview=${large.preview} near=${deep && !large.close && (() => large.setClose(true))} /></aside></div>`;
  }
  const map = view !== 'list' && html`<div class="mapcol side">${deep ? html`<${View3D} ed=${ed} sel=${sel} select=${select} lead=${lead} corner=${corner} />` : html`<${MapView} ed=${ed} sel=${sel} select=${select} addPoint=${addPoint} legIndex=${route < 0 ? null : route} lead=${lead} corner=${corner} />`}
    ${view === 'map' && html`<${Picked} ed=${ed} sel=${sel} toList=${() => setView(narrow ? 'list' : 'both')} />`}</div>`;
  return html`<div class="body split flight" data-view=${view}><div class="viewbar"><${Segments} label="Show" value=${view} options=${VIEWS} set=${setView} /></div>
    ${view !== 'map' && html`<div class="stack"><${Head} icon="route">Legs, in the order they are flown<//>
      <div class="row"><${Ask} ideas=${ideas} kind="route" disabled=${!Number.isFinite(sc.place?.lat)}>Suggest three routes<//></div>
      ${!sc.legs.length && html`<p class="soft">A flight is usually a take-off, a route and a landing. Set the start in Scene first, and each leg fills itself in.</p>`}
      <ol class="legs stack">${sc.legs.map((l, i) => html`<li key=${i} data-on=${i === on}><button class="head" aria-expanded=${i === on} onClick=${() => select(i === on ? null : { kind: 'leg', i })}><${Icon} name=${LEGS[l.do] ? l.do : 'route'} />${legName(l)}<${Icon} name="chevron" /></button>
        ${i === on && html`<div class="in">${fields(l, i) ?? html`<p class="bad">The app doesn't know this kind of leg.</p>`}
          <div class="row"><button disabled=${!i} onClick=${() => shift(i, -1)}><${Icon} name="up" />Earlier</button><button disabled=${i === sc.legs.length - 1} onClick=${() => shift(i, 1)}><${Icon} name="down" />Later</button><button class="quiet push" onClick=${() => { ed.edit((s) => s.legs.splice(i, 1)); select(null); }}><${Icon} name="trash" />Remove leg</button></div></div>`}</li>`)}</ol>
      <div><h3 class="ih" style=${{ marginBottom: '8px' }}><${Icon} name="plus" /><span>Add a leg</span></h3><div class="row">${Object.entries(LEGS).map(([k, n]) => html`<button onClick=${() => add(k)}><${Icon} name=${k} />${n}</button>`)}</div></div>
    </div>`}${map}</div>`;
}

// Shots ---------------------------------------------------------------------------------------------
const SHOT_VIEWS = [['list', 'List', 'list'], ['both', 'Both', 'columns'], ['details', 'Details', 'camera']];
const LOOKS = { panel: 'Panel', left: 'Left', right: 'Right', up: 'Up', throttle: 'Throttle' };

// What the plan says of shot n: ready, filmed with a problem, skipped, or filmed only if its moment happens.
const STATUS = { ok: 'ready', fix: 'to fix', skip: 'would be skipped', maybe: 'only if it happens' };
const MARK = { ok: '\u2713', fix: '!', skip: '\u00d7', maybe: '?' };
const LABEL = { ok: 'Ready', fix: 'Has a problem to fix', skip: 'Would be skipped', maybe: 'Filmed only if its moment happens' };
function shotStatus(r, n) {
  const y = r?.shots?.[n];
  if (!y) return null;
  const bad = (r.problems ?? []).filter((p) => p.at === `shots[${n}]`);
  const k = y.t0 === null ? (y.why === 'maybe' && !bad.length ? 'maybe' : 'skip') : bad.some((p) => p.code === 'wrong-moment') ? 'skip' : bad.length ? 'fix' : 'ok';
  // Until the ground heights are in, a shot without a problem is not yet known to be ready.
  return k === 'ok' && r.pending ? null : { k, bad, label: LABEL[k] };
}

export function Shots({ ed, sel, select, ideas, large }) {
  const sc = ed.scenario, r = ed.result, lib = ed.library, i = sel?.kind === 'shot' ? sel.i : -1, s = sc.shots[i];
  // With the details hidden, a chosen shot still shows them; going back to the list lets go of it.
  const kept = usePrefs().shots ?? 'both', view = kept === 'list' && s ? 'both' : kept;
  const setView = (v) => { if (v === 'list') select(null); setPref('shots', v); };
  const cues = [...new Set((r?.cues ?? []).map((c) => c.cue))];
  const beatOf = (n) => (sc.story?.beats ?? []).find((b) => (b.shots ?? []).includes(n))?.beat ?? '';
  const edit = (f, key) => ed.edit((x) => f(x.shots[i], x), key && `${key}-${s?.name}`);
  const add = (cockpit) => {
    const name = freeName(sc.shots.map((x) => x.name), cockpit ? 'cockpit' : 'shot');
    ed.edit((x) => x.shots.push(cockpit ? { name, sec: 14, head: { aircraft: x.aircraft, looks: [] } } : { name, take: '' }));
    select({ kind: 'shot', i: ed.scenario.shots.length - 1 });
  };
  const cueSet = (v) => { let to = i; edit((x, all) => { if (v) x.cue = v; else { delete x.cue; delete x.delaySec; } to = reorder(all, i, r?.cues); }); select({ kind: 'shot', i: to }); };
  const groups = moveGroups(lib.takes);
  const take = lib.takes[s?.take], t = r?.shots?.[i];
  const kinds = new Set(sc.shots.map((x) => x.take).filter(Boolean));
  const status = (n) => shotStatus(r, n), counts = {};
  for (let n = 0; n < sc.shots.length; n++) { const k = status(n)?.k; if (k) counts[k] = (counts[k] ?? 0) + 1; }
  const in3d = (t?.t0 ?? t?.want) == null ? html`<p class="small soft">3D can show it once it has its moment in the flight.</p>` : html`<div><button class="see3d" onClick=${large.see}><${Icon} name="eye" />See it in 3D</button></div>`;
  const here = s && status(i), film = ed.film, taken = filmStatus(film, sc.shots), tally = {};
  for (const x of taken ?? []) tally[x.k] = (tally[x.k] ?? 0) + 1;
  return html`<div class="body split shots" data-view=${view}><div class="viewbar"><${Segments} label="Show" value=${view} options=${SHOT_VIEWS} set=${setView} /></div>
    ${view !== 'details' && html`<div class="stack"><div class="row"><${Head} icon="camera">Shots, in filming order<//><span class="small soft push">${kinds.size} camera moves, ${[...kinds].filter((k) => k.startsWith('epic-')).length} large scale</span></div>
      ${taken && html`<div class="recorded" data-now=${film.now}><p role="status"><b>${tally.filmed ?? 0} of ${sc.shots.length} shots recorded</b><span class="small soft">${film.now ? `Recording now (${film.name})` : film.recordings > 1 ? `In ${film.recordings} recordings, the last one ${film.name}` : `In ${film.name}`}</span></p>
        <progress max=${sc.shots.length || 1} value=${tally.filmed ?? 0} aria-label="Shots recorded"></progress>
        <p class="tally small">${Object.keys(TAKEN).filter((k) => tally[k] && k !== 'filmed').map((k) => html`<span><span class=${`st ${TAKEN[k][0]}`} aria-hidden="true">${TAKEN[k][1]}</span>${tally[k]} ${TAKEN[k][3]}</span>`)}</p></div>`}
      ${Object.keys(counts).length > 0 && html`<p class="tally small" role="status"><b>${taken ? 'The plan, before flying:' : 'The plan:'}</b>${Object.keys(STATUS).filter((k) => counts[k]).map((k) => html`<span><span class=${`st ${k}`} aria-hidden="true">${MARK[k]}</span>${counts[k]} ${STATUS[k]}</span>`)}</p>`}
      ${sc.shots.length > 0 && html`<p class="small soft">One camera films the shots one at a time, in this order, each when its moment comes. A shot whose moment passes while the camera is still busy is skipped, and the next one goes on. Not every shot has to be filmed: the cut keeps the best, and the review can film the missing ones again.</p>`}
      <div class="row"><${Ask} ideas=${ideas} kind="shots" disabled=${!sc.legs.length}>Plan all the shots<//></div>
      ${!sc.shots.length && html`<p class="soft">Plan at least 14 different camera moves, 5 of them large scale. The cut keeps the best.</p>`}
      <ol class="shotlist">${sc.shots.map((x, n) => { const y = r?.shots?.[n], st = status(n), tk = taken?.[n], why = tk?.why ?? (tk?.k !== 'filmed' && st && st.k !== 'ok' && (st.bad[0]?.message ?? st.label));
        const mk = tk ? { cls: tk.cls, mark: tk.mark, label: tk.label } : st && { cls: st.k, mark: MARK[st.k], label: st.label };
        return html`<li key=${x.name || n} data-taken=${tk?.k}><button class="pick" aria-current=${n === i} aria-describedby=${why ? `why${n}` : null} onClick=${() => select({ kind: 'shot', i: n })}><span class="when">${mk && html`<span class=${`st ${mk.cls}`} role="img" aria-label=${tk ? null : mk.label} aria-hidden=${tk ? 'true' : null} title=${mk.label}>${mk.mark}</span>`}<span class=${y && y.t0 === null ? 'bad' : ''}>${y?.t0 != null ? clock(y.t0) : y && tk?.k !== 'filmed' ? (y.why === 'maybe' ? 'maybe' : 'skipped') : ''}</span></span><span>${x.name || 'No name'}${tk && html` <span class="took">${tk.label}</span>`}</span><span class="x">${x.head ? "Pilot's seat" : lib.takes[x.take]?.title ?? (x.take || 'No camera move')}</span><span class="x small soft">${x.cue ? cueName(x.cue) : 'When the camera is free'}${x.delaySec ? ` + ${x.delaySec} s` : ''}</span>${why && html`<span id=${`why${n}`} class=${`why small ${tk?.why || st?.k !== 'maybe' ? 'bad' : 'soft'}`}>${why}${!tk?.why && st.bad.length > 1 ? ` (+${st.bad.length - 1} more)` : ''}</span>`}</button></li>`; })}</ol>
      <div class="row"><button onClick=${() => add(false)}><${Icon} name="camera" />Add a shot from outside</button><button onClick=${() => add(true)}><${Icon} name="seat" />Add a shot from the pilot's seat</button></div></div>`}
    ${view !== 'list' && html`<div class="stack side">${!s ? html`<${Head} icon="camera">No shot selected<//><p class="soft">${view === 'details' ? 'Choose one on the timeline, or show the list.' : 'Choose one in the list or on the timeline.'} On the timeline, drag a shot sideways to change when it starts.</p>` : html`
      <div class="row"><${Head} icon=${s.head ? 'seat' : 'camera'}>Shot<//><button class="quiet push" onClick=${() => { ed.edit((x) => removeShot(x, i)); select(null); }}><${Icon} name="trash" />Remove shot</button></div>
      ${taken?.[i] && (() => { const tk = taken[i], g = tk.got; return html`<p class="small withicon" role="status"><span class=${`st ${tk.cls}`} aria-hidden="true">${tk.mark}</span><span><b>${tk.label}</b>${g?.t0 != null ? `, ${clock(g.t0)} to ${clock(g.t1)} into ${g.in}` : ''}${g?.steady != null ? `, steady ${Math.round(g.steady * 100)} % of it` : ''}.${tk.why ? ` ${tk.why}` : ''}</span></p>`; })()}
      ${here && here.k !== 'ok' && html`<div class=${`shotnote ${here.k}`} role="status"><p><span class=${`st ${here.k}`} aria-hidden="true">${MARK[here.k]}</span><b>${here.label}</b></p>${here.bad.length > 0 && html`<ul>${here.bad.map((p) => html`<li>${p.message}</li>`)}</ul>`}</div>`}
      <${Ask} ideas=${ideas} kind="shot" target=${i}>Other ideas for this shot<//>
      <${Text} key=${`n${i}`} label="Name" value=${s.name} set=${(v) => ed.edit((x) => renameShot(x, i, v), `shot-name-${i}`)} />
      ${s.head ? html`<${Num} key=${`s${i}`} label="Length, s" value=${s.sec} min=${2} max=${120} set=${(v) => edit((x) => { x.sec = v; }, 'sec')} />
        <div class="stack"><${Head} as="h3" icon="eye">Glances<//>${(s.head.looks ?? []).map((l, n) => html`<div class="row" key=${n} style=${{ alignItems: 'end' }}><div style=${{ flex: '1 1 90px' }}><${Num} label="At, s" value=${l.at} min=${0} max=${120} step="0.5" set=${(v) => edit((x) => { x.head.looks[n].at = v; }, `la${n}`)} /></div>
          <div style=${{ flex: '1 1 110px' }}>${typeof l.look === 'string' ? html`<${Pick} label="Look at" value=${l.look} options=${Object.entries(LOOKS)} set=${(v) => edit((x) => { x.head.looks[n].look = v; })} />` : html`<span class="small soft">Own angle</span>`}</div>
          <button class="iconbtn" aria-label="Remove glance" title="Remove" onClick=${() => edit((x) => x.head.looks.splice(n, 1))}><${Icon} name="trash" /></button></div>`)}
          ${(s.head.looks ?? []).length < 2 ? html`<div><button onClick=${() => edit((x) => { (x.head.looks ??= []).push({ at: 3, look: 'panel', sec: 1.2 }); })}><${Icon} name="plus" />Add a glance</button></div>` : html`<p class="small soft">More than two glances looks nervous.</p>`}</div>${in3d}`
        : html`<${Pick} label="Camera move" value=${s.take} options=${groups} set=${(v) => edit((x) => { x.take = v; })} />
          ${take && html`<p class="small soft">${take.description} ${needs(take.when)}</p>`}
          ${take && html`<${Drawing} take=${take.take} />`}${take && in3d}
          ${lib.movesError && html`<p class="small bad withicon"><${Icon} name="alert" /><span>${lib.movesError}</span></p>`}
          <details><summary class="withicon"><${Icon} name="info" />A camera move of yours is missing?</summary><p class="small soft">New camera moves of Shot Director appear here by themselves. For a take or a sequence you made in its panel in the simulator, press Save file there once.</p></details>
          <${NewMove} key=${`m${i}`} ed=${ed} ideas=${ideas} i=${i} />
          ${take && ['made', 'run'].includes(take.source) && html`<${Tested} key=${s.take} ed=${ed} ideas=${ideas} id=${s.take} take=${take} i=${i} />`}`}
      <${Pick} label="Starts when" value=${s.cue} options=${[['', 'The camera is free'], ...cues.map((c) => [c, cueName(c)])]} set=${cueSet} />
      ${s.cue && html`<${Num} key=${`d${i}`} label="Seconds after that" value=${s.delaySec ?? 0} min=${0} max=${3600} set=${(v) => edit((x) => put(x, 'delaySec', v || undefined), 'delay')} />`}
      ${t?.t0 != null && html`<p class="small soft">About ${clock(t.t0)} to ${clock(t.t1)} into the flight.</p>`}
      <${Tick} label="Wait until the aircraft is steady" value=${s.stable} set=${(v) => edit((x) => put(x, 'stable', v || undefined))} />
      <${Pick} label="Part of the story" value=${beatOf(s.name)} options=${[['', 'None yet'], ...lib.beats.map((b) => [b, BEATS[b][0]])]} set=${(v) => ed.edit((x) => setBeat(x, s.name, v, lib.beats))} />
      <details><summary class="withicon"><${Icon} name="clock" />Waiting and distance</summary><div class="stack" style=${{ paddingTop: '8px' }}><${Num} key=${`m${i}`} label="Longest wait for its moment, s" value=${s.maxWaitSec} min=${1} max=${7200} empty placeholder="600" set=${(v) => edit((x) => put(x, 'maxWaitSec', v), 'mw')} />
        ${!s.head && html`<${Num} key=${`h${i}`} label="Hold still cameras for, s" value=${s.holdSec} min=${2} max=${30} empty set=${(v) => edit((x) => put(x, 'holdSec', v), 'hs')} /><${Num} key=${`x${i}`} label="Let the aircraft fly away to, m" value=${s.maxDistanceM} min=${50} max=${20000} empty set=${(v) => edit((x) => put(x, 'maxDistanceM', v), 'md')} />`}
        <${Tick} label="Wait until the aircraft suits the camera move" value=${s.waitWhen} set=${(v) => edit((x) => put(x, 'waitWhen', v || undefined))} /></div></details>`}</div>`}</div>`;
}
