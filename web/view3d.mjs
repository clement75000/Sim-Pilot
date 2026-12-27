// The route in 3D, in the map's place on the Flight tab. To look and to choose: places are moved on the map, heights
// on the timeline or in the list. What is too low comes from the plan's own check, never from the relief drawn here.
import { html, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
import { PLANE, placeNames } from './map.mjs';
import { light, moment as momentOf, sunAt, sunWords } from './sky.mjs';
import { useWidth } from './parts.mjs';
import { clock } from './words.mjs';
import { Icon, setPref, useMedia, usePrefs } from './shell.mjs';

/** The box the route is in, as the server wants it; across the 180° line, west is more than east. */
export function boxOf(places) {
  const lats = places.map((p) => p.lat), first = places[0].lon, lons = places.map((p) => p.lon - 360 * Math.round((p.lon - first) / 360));
  const turn = (x) => ((((x + 180) % 360) + 360) % 360) - 180;
  // To 0.01°, outwards: a waypoint moved a little asks for the same ground.
  const down = (x) => Math.floor(x * 100) / 100, up = (x) => Math.ceil(x * 100) / 100;
  return { south: Math.max(-90, down(Math.min(...lats))), north: Math.min(90, up(Math.max(...lats))), west: +turn(down(Math.min(...lons))).toFixed(2), east: +turn(up(Math.max(...lons))).toFixed(2) };
}

/** The ground around these places: the last one that came, and whether another is on its way. */
function useGround(places) {
  const [state, set] = useState({ ground: null, waiting: true, error: null });
  const query = places.length ? new URLSearchParams(boxOf(places)).toString() : null;
  useEffect(() => {
    if (!query) return undefined;
    let gone = false, timer = null;
    const ask = async () => {
      let again = 15000;
      try {
        const g = await call('GET', `ground?${query}`);
        if (gone) return;
        set((s) => ({ ground: g.heights ? g : s.ground, waiting: !g.heights, error: g.error }));
        if (g.heights) return;
        if (!g.error) again = 400;
      } catch (e) {
        if (gone) return;
        set((s) => ({ ...s, error: e.message }));
      }
      timer = setTimeout(ask, again);
    };
    timer = setTimeout(ask, 250); // not at every step of a drag
    return () => { gone = true; clearTimeout(timer); };
  }, [query]);
  return state;
}

/** The place's time zone; null until it is known. */
function useZone(place) {
  const [zone, setZone] = useState(null), at = Number.isFinite(place?.lat) && Number.isFinite(place?.lon) ? `lat=${place.lat.toFixed(1)}&lon=${place.lon.toFixed(1)}` : null;
  useEffect(() => {
    let gone = false;
    setZone(null);
    if (at) call('GET', `zone?${at}`).then((r) => { if (!gone) setZone(r.zone); }, () => {});
    return () => { gone = true; };
  }, [at]);
  return zone;
}

/** The path of the latest flight, asked again every 10 s while the aircraft flies and once it has landed. */
function useFlown(run, flying) {
  const [path, setPath] = useState([]);
  useEffect(() => {
    if (!run) return undefined;
    let gone = false, timer = null;
    const ask = () => { call('GET', `flown/${encodeURIComponent(run)}`).then((r) => { if (!gone) setPath(r.path); }, () => {}); if (flying) timer = setTimeout(ask, 10000); };
    ask();
    return () => { gone = true; clearTimeout(timer); };
  }, [run, flying]);
  return path;
}

/** The page's colours as plain ones: three.js can't read light-dark(). */
function palette(el) {
  const out = {}, probe = document.createElement('i');
  el.append(probe);
  for (const k of ['low', 'mid', 'high', 'ink', 'line', 'mag', 'bad', 'page']) { probe.style.color = `var(--${k})`; out[k] = getComputedStyle(probe).color; }
  probe.remove();
  return out;
}

// The width of the picture the shot's camera sees, as in the style sheet.
const camWidth = (w) => Math.min(320, w * 0.45);
const same = (a, b) => a?.kind === 'leg' && a.i === b.i && a.p === b.p;
const target = (at) => { const m = /^legs\[(\d+)\](?:\.points\[(\d+)\])?/.exec(at); return m && { kind: 'leg', i: +m[1], ...(m[2] && { p: +m[2] }) }; };

export function View3D(props) {
  const [anyway, setAnyway] = useState(false), filming = !!props.ed.film?.now;
  useEffect(() => { if (!filming) setAnyway(false); }, [filming]);
  // Drawing would take the graphics card away from the simulator.
  if (filming && !anyway) return html`<${Bare} ...${props}><p><b>3D is paused while the flight is filmed</b></p><p class="soft">The simulator needs the graphics card. The map shows where the aircraft is.</p>
    <button onClick=${() => setAnyway(true)}>Show 3D anyway</button><//>`;
  if (!props.ed.result?.samples?.length) return html`<${Bare} ...${props}><p class="soft">${!props.ed.result ? 'Working out the flight.' : 'The route appears here once every leg is complete.'}</p><//>`;
  return html`<${Drawn} ...${props} />`;
}

// How the camera was left, for the next time the same place is shown: closing the large view, or a look at the map, keeps it.
let left = null;

const Bare = ({ lead, corner, children }) => html`<div class="mapbox"><div class="mapbar">${lead}</div><div class="v3d"><div class="corner">${corner}</div><div class="v3dnote">${children}</div></div></div>`;

function Drawn({ ed, sel, select, lead, corner, big, close: along = false, setClose: setAlong }) {
  const { samples, runways, problems, notes } = ed.result, sc = ed.scenario;
  const [box, w] = useWidth(), canvas = useRef(), scene = useRef(null), over = useRef();
  const [why, setWhy] = useState(''), [ready, setReady] = useState(false), [, moved] = useState(0), [tries, setTries] = useState(0);
  const prefs = usePrefs(), dark = useMedia('(prefers-color-scheme: dark)'), tall = !!prefs.tall3d;
  const { ground, waiting, error } = useGround(samples);
  // The tiles know the sea's floor too. Land is below 0 m in few places: where the plan's own heights say so.
  const floor = samples.reduce((a, s) => Math.min(a, s.ground_ft === null ? 0 : Math.floor(s.ground_ft / 3.28084 / 10) * 10), 0);

  // The planned height where one is known: a waypoint may have none of its own.
  const plan = new Map(ed.result.waypoints.map((p) => [p.at, p.alt_ft]));
  const marks = sc.legs.flatMap((l, i) => (l.do === 'route' ? (l.points ?? []).map((p, n) => ({ ...p, name: p.name ?? `Waypoint ${n + 1}`, at: `legs[${i}].points[${n}]`, sel: { kind: 'leg', i, p: n } }))
    : l.do === 'orbit' ? [{ ...l, name: 'Orbit', at: `legs[${i}]`, sel: { kind: 'leg', i } }] : []))
    .filter((m) => Number.isFinite(m.lat) && Number.isFinite(m.lon)).map((m) => ({ ...m, alt_ft: plan.get(m.at) ?? m.alt_ft ?? samples.find((s) => s.at === m.at)?.alt_ft ?? 0 }));
  const near = (t) => samples.reduce((a, s) => (Math.abs(s.t - t) < Math.abs(a.t - t) ? s : a));
  const low = [...problems.map((p) => ({ p, sure: true })), ...notes.map((p) => ({ p, sure: false }))].filter((x) => x.p.code === 'terrain' && x.p.spans);
  const flags = low.filter((x) => x.sure).map(({ p }) => { const s = near(p.t); return { lat: s.lat, lon: s.lon, alt_ft: s.alt_ft, t: p.t, message: p.message, sel: target(p.at) }; });
  // The moment of what is selected: of a waypoint, the worst one of a warning's place, or the start of a shot.
  const shot = sel?.kind === 'shot' && ed.result.shots[sel.i], shotT = shot ? shot.t0 ?? shot.want : null;
  const moment = shotT ?? ed.result.waypoints.find((p) => p.at === (sel?.p === undefined ? `legs[${sel?.i}]` : `legs[${sel.i}].points[${sel.p}]`))?.t ?? (sel?.kind === 'leg' ? ed.result.legs.find((l) => l.i === sel.i)?.t0 : null) ?? null;
  // In the large view a selected shot is shown as its camera would film it, moment by moment.
  const cam = big && shotT !== null ? { shot: sc.shots[sel.i], take: ed.library?.takes[sc.shots[sel.i]?.take]?.take, t0: shotT, t1: shotT + shot.sec } : null, camKey = JSON.stringify(cam);
  const [u, setU] = useState(0), [playing, setPlaying] = useState(false), pane = useRef(null);
  // The sun at the moment of what is selected, else at the start; and the clouds of the Scene tab.
  const day = prefs.sky3d !== false, zone = useZone(sc.place), at0 = sc.date && sc.time && Number.isFinite(sc.place?.lon) ? momentOf(sc.date, sc.time, zone, sc.place.lon) : null;
  const sunT = cam ? cam.t0 : moment ?? 0, sun = at0 && sunAt(at0.ms + sunT * 1000, sc.place.lat, sc.place.lon), base = sc.weather?.above_ground ? (samples[0].ground_ft ?? 0) / 3.28084 : 0;
  const clouds = (sc.weather?.clouds ?? []).filter((c) => c.cover > 0 && c.top_m > c.bottom_m).map((c) => ({ bottom: base + c.bottom_m, top: base + c.top_m, cover: Math.min(1, c.cover), density: c.density ?? 0.8 }));
  const weather = sun && { light: light(sun, Math.max(0, ...clouds.map((c) => c.cover))), clouds, haze: sc.weather?.haze }, skyKey = JSON.stringify(weather);
  const plane = ed.plane, flown = useFlown(ed.run, !!plane), [follow, setFollow] = useState(false);
  const film = shotT === null ? [] : [{ ...near(shotT), name: sc.shots[sel.i]?.name ?? 'Shot' }];
  const route = { samples, runways, marks: [...marks, ...flags, ...film], low: low.flatMap(({ p, sure }) => p.spans.map(([from, to]) => ({ from, to, sure }))) };

  useEffect(() => { // three.js comes only now, the first time
    let gone = false, mine = null;
    setWhy('');
    const el = canvas.current;
    const lost = (e) => { e.preventDefault(); if (!gone) { setReady(false); setWhy('lost'); } };
    el.addEventListener('webglcontextlost', lost);
    import('./scene3d.mjs').then(({ Scene3D }) => {
      if (gone) return;
      try { mine = new Scene3D(el, () => moved((n) => n + 1)); } catch { return setWhy('none'); }
      scene.current = mine;
      setReady(true);
    }, () => { if (!gone) setWhy('load'); });
    return () => { gone = true; el.removeEventListener('webglcontextlost', lost); if (mine?.ground && !mine.atShot) left = { at: ed.run + placeKey.current, look: { ...mine.look }, turned: mine.turned }; mine?.close(); scene.current = null; setReady(false); };
  }, [tries]);

  const place = `${sc.place?.lat},${sc.place?.lon}`, shown = useRef(place), placeKey = useRef(place);
  placeKey.current = place;
  const drawn = useRef(null), shape = JSON.stringify(route);
  useEffect(() => { if (ready) scene.current.size(box.current.clientWidth, box.current.clientHeight); });
  useEffect(() => {
    if (!ready || !ground) return;
    const colors = palette(box.current), first = drawn.current !== scene.current;
    scene.current.setGround(ground, floor, colors);
    scene.current.setRoute(route, colors);
    if (first) { drawn.current = scene.current; scene.current.tall(tall ? 2 : 1); scene.current.fit(); if (left?.turned && left.at === ed.run + place) scene.current.back(left.look); }
  }, [ready, ground, floor, prefs.theme, dark]);
  useEffect(() => { if (ready && scene.current.ground) scene.current.setRoute(route, palette(box.current)); }, [shape]);
  // Another place altogether: show it, as the map does.
  useEffect(() => { if (ready && ground && shown.current !== place) { shown.current = place; scene.current.fit(); } }, [ground, place]);
  useEffect(() => { if (ready) scene.current.tall(tall ? 2 : 1); }, [tall]);
  useEffect(() => { setU(0); setPlaying(false); }, [camKey]);
  useEffect(() => { if (ready && scene.current.ground) { scene.current.u = u; scene.current.setShot(cam?.take || cam?.shot.head ? cam : null, palette(box.current)); } }, [camKey, shape, ready, ground, floor, prefs.theme, dark]);
  useEffect(() => { if (ready) scene.current.moment(u); }, [u]);
  useEffect(() => { if (ready && scene.current.pane !== pane.current) { scene.current.pane = pane.current; scene.current.draw(); } });
  useEffect(() => {
    if (!playing) return undefined;
    let id = 0, last = null, at = u >= 1 ? 0 : u;
    const step = (now) => {
      at = Math.min(1, at + (last === null ? 0 : (now - last) / 1000 / (cam.t1 - cam.t0)));
      last = now;
      setU(at);
      if (at < 1) id = requestAnimationFrame(step); else setPlaying(false);
    };
    id = requestAnimationFrame(step);
    return () => cancelAnimationFrame(id);
  }, [playing]);
  useEffect(() => { if (ready && scene.current.ground) scene.current.setSky(weather, day); }, [skyKey, day, ready, ground, floor]);
  useEffect(() => {
    if (!ready || !scene.current.ground) return;
    scene.current.setFlown(plane ? [...flown, [plane.lat, plane.lon, plane.alt_ft ?? 0]] : flown, !!plane, palette(box.current));
    if (!plane) setFollow(false);
  }, [flown, plane, ready, ground, floor, prefs.theme, dark]);
  // Along the route: from behind and above the path, at what is selected, and again at the next thing selected.
  const go = moment ?? flags[0]?.t ?? ed.result.waypoints[0]?.t ?? 0;
  useEffect(() => { if (along && ready && scene.current.ground) { if (scene.current.shot) scene.current.fitShot(camWidth(box.current.clientWidth) + 20); else scene.current.along(go); } }, [along, go, ready, !!ground, shape, camKey]);
  const free = () => { if (along) setAlong(false); };

  // One finger or the mouse turns it; two fingers, the right button or Shift slide it; the wheel and a pinch zoom.
  const fingers = useRef(new Map()), local = (e) => [e.clientX, e.clientY];
  const pair = () => { const [a, b] = [...fingers.current.values()]; return { d: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2 }; };
  const down = (e) => { over.current.setPointerCapture(e.pointerId); fingers.current.set(e.pointerId, local(e)); };
  const move = (e) => {
    const was = fingers.current.get(e.pointerId), s = scene.current;
    if (!was || !s) return;
    const now = local(e), two = fingers.current.size === 2 && pair();
    fingers.current.set(e.pointerId, now);
    free();
    if (two) { const next = pair(); s.zoom(two.d / next.d); s.slide(next.x - two.x, next.y - two.y); }
    else if (fingers.current.size === 1) { const dx = now[0] - was[0], dy = now[1] - was[1]; if (e.shiftKey || e.buttons & 2) s.slide(dx, dy); else s.turn(-dx * 0.35, dy * 0.3); }
  };
  const lift = (e) => fingers.current.delete(e.pointerId);
  const keys = (e) => {
    const s = scene.current, k = e.key;
    if (!s || e.target !== over.current || e.ctrlKey || e.metaKey || e.altKey) return;
    const arrow = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[k];
    if (arrow) { if (e.shiftKey) s.slide(-arrow[0] * 40, arrow[1] * 40); else s.turn(arrow[0] * 10, arrow[1] * 6); }
    else if (k === '+' || k === '=') s.zoom(0.8);
    else if (k === '-') s.zoom(1.25);
    else return;
    free();
    e.preventDefault();
  };
  useEffect(() => { // not passive, so the page doesn't scroll as well
    const el = over.current, on = (e) => { e.preventDefault(); scene.current?.zoom(Math.exp(clampWheel(e) * 0.0015)); };
    el.addEventListener('wheel', on, { passive: false });
    return () => el.removeEventListener('wheel', on);
  }, []);

  const live = ready && ground && scene.current?.ground, spots = live ? scene.current.spots() : [];
  const card = live && scene.current.shot ? { w: camWidth(w), h: camWidth(w) * 0.5625 + 56 } : null; // the picture and its buttons
  const inside = (q) => q && q.x > 4 && q.y > 4 && q.x < scene.current.w - 4 && q.y < scene.current.h - 4 && !(card && q.x < card.w + 16 && q.y > scene.current.h - card.h - 16);
  const dots = marks.map((m, i) => ({ ...m, ...spots[i], on: same(sel, m.sel), seen: live && inside(spots[i]) })).filter((m) => m.seen).sort((a, b) => b.on - a.on);
  const warn = flags.map((m, i) => ({ ...m, ...spots[marks.length + i], seen: live && inside(spots[marks.length + i]) })).filter((m) => m.seen);
  // Each warning at the first height, above its place or else below, where it covers no waypoint and no other warning.
  const tags = [];
  for (const m of warn) {
    const { w: W, h: H } = scene.current, ys = [-40, -72, -104, 40, 72, 104].map((d) => m.y + d), xs = [0, -92, 92].map((d) => Math.max(48, Math.min(W - 48, m.x + d)));
    const open = ([x, y]) => y > 18 && y < H - 18 && !(x > W - 160 && y < (sun ? 176 : 124)) && !(plane && (W < 560 ? x < 190 && y < 72 : x > W - 220 && y > H - 104)) && !(card && x < card.w + 56 && y > H - card.h - 32) && !tags.some((o) => Math.abs(o.tx - x) < 90 && Math.abs(o.ty - y) < 32); // the corner has its buttons
    const all = xs.flatMap((x) => ys.map((y) => [x, y])), best = all.find((q) => open(q) && !dots.some((d) => Math.abs(d.x - q[0]) < 56 && Math.abs(d.y - q[1]) < 26)) ?? all.find(open) ?? [xs[0], Math.max(20, ys[0])];
    tags.push({ ...m, tx: best[0], ty: best[1] });
  }
  const names = placeNames(dots.map((m) => ({ x: m.x, y: m.y, name: m.name, always: m.on })), [...tags.map((t) => [t.tx - 44, t.ty - 14, t.tx + 44, t.ty + 14]), ...(card ? [[0, scene.current.h - card.h - 16, card.w + 16, scene.current.h]] : [])]);
  const lastSpot = film.length ? spots[marks.length + flags.length] : null, seenShot = live && !card && inside(lastSpot) ? lastSpot : null;
  const now3d = card && scene.current.filmSpots(), pp = live && scene.current.plane ? scene.current.spot(scene.current.plane) : null, following = follow && !!scene.current?.following;
  // The way the shot's camera looks, to say where the sun is in its picture.
  const v = card && scene.current.view, to = v ? (Math.atan2(v.to[0] - v.eye[0], v.eye[2] - v.to[2]) * 180) / Math.PI : null;
  const clockAt = at0 && new Date(at0.ms + at0.add + sunT * 1000).toISOString().slice(11, 16);
  const press = (f) => ({ onPointerDown: (e) => e.stopPropagation(), onClick: f, onKeyDown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); f(); } } });
  const az = scene.current?.look.az ?? 0, told = flags.filter((m) => same(sel, m.sel)), unsure = low.some((x) => !x.sure);
  const broken = { none: ['This browser can\'t show 3D', 'The map shows the same route. In the browser\'s settings, graphics acceleration may be turned off.'],
    load: ['The 3D view could not be loaded', 'Is Sim Pilot still running? The map shows the same route.'], lost: ['The 3D view stopped', 'The graphics card was needed elsewhere. The map shows the same route.'] }[why];

  return html`<div class="mapbox"><div class="mapbar bar3d">${lead}
      <button title="Whole route" disabled=${!live} onClick=${() => { free(); scene.current.fit(); }}><${Icon} name="fit" /><span class="most">Whole route</span></button>
      <button title="From above" disabled=${!live} onClick=${() => { free(); scene.current.fit(0, 90); }}><${Icon} name="map" /><span class="more">From above</span></button>
      ${big && html`<button class=${`alongbtn ${along ? 'go' : ''}`} title=${cam ? 'Close to the selected shot' : 'Along the route, at what is selected'} aria-pressed=${along} disabled=${!live} onClick=${() => setAlong(!along)}><${Icon} name="plane" /><span class="more">${cam ? 'Close to the shot' : 'Along the route'}</span></button>`}
      <button class=${`push ${tall ? 'go' : ''}`} aria-pressed=${tall} title="Show every height twice as tall" onClick=${() => setPref('tall3d', !tall)}>2×<span class="more">height</span></button>
      <button class="iconbtn" aria-label="Zoom out" title="Zoom out" disabled=${!live} onClick=${() => scene.current.zoom(1.5)}><${Icon} name="minus" /></button><button class="iconbtn" aria-label="Zoom in" title="Zoom in" disabled=${!live} onClick=${() => scene.current.zoom(1 / 1.5)}><${Icon} name="plus" /></button></div>
    <div class="v3d" ref=${box} data-w=${w}><canvas key=${tries} ref=${canvas} aria-hidden="true"></canvas>
      <svg ref=${over} tabindex="0" role="group" aria-label="The route in 3D. Arrow keys turn it, with Shift they slide it, plus and minus zoom." onPointerDown=${down} onPointerMove=${move} onPointerUp=${lift} onPointerCancel=${lift} onKeyDown=${keys} onContextMenu=${(e) => e.preventDefault()}>
        ${dots.map((m, i) => { const n = names[i]; return html`<g key=${m.at} class="pick3d" tabindex="0" role="button" aria-pressed=${m.on} aria-label=${`${m.name}, ${Math.round(m.alt_ft).toLocaleString()} feet`} ...${press(() => select(m.sel))}><title>${m.name}</title>
          <circle cx=${m.x} cy=${m.y} r="22" fill="transparent" /><path d=${`M${m.x} ${m.y - 9}l9 9l-9 9l-9-9z`} fill=${m.on ? 'var(--mag)' : 'var(--bg)'} stroke="var(--mag)" stroke-width="3" />${n && html`<text class="b" x=${n.x} y=${n.y} text-anchor=${n.anchor}>${m.name}</text>`}</g>`; })}
        ${seenShot && html`<g role="img" aria-label=${`Shot ${film[0].name} starts here`}><circle cx=${seenShot.x} cy=${seenShot.y} r="8" fill="var(--high)" stroke="var(--ink)" stroke-width="2.5" /><text x=${seenShot.x + 13} y=${seenShot.y + 22}>${film[0].name}, ${clock(shotT)}</text></g>`}
        ${now3d && html`<g class="nowcam" role="img" aria-label="The camera and the aircraft at this moment">${inside(now3d.eye) && inside(now3d.craft) && !now3d.inside && html`<path d=${`M${now3d.eye.x} ${now3d.eye.y}L${now3d.craft.x} ${now3d.craft.y}`} stroke="var(--ink)" stroke-width="1.5" stroke-dasharray="4 4" />`}
          ${inside(now3d.craft) && !now3d.inside && !(scene.current.atShot && !scene.current.still) && html`<path d=${`M${now3d.craft.x} ${now3d.craft.y - 6}l5 10h-10z`} fill="var(--mag)" stroke="var(--bg)" stroke-width="1.5" />`}
          ${inside(now3d.eye) && html`<circle cx=${now3d.eye.x} cy=${now3d.eye.y} r="7" fill="var(--high)" stroke="var(--ink)" stroke-width="2.5" /><text x=${now3d.eye.x} y=${now3d.eye.y + 24} text-anchor="middle">Camera</text>`}</g>`}
        ${inside(pp) && html`<path class="plane3d" role="img" aria-label="The aircraft now" d=${PLANE} transform=${`translate(${pp.x} ${pp.y}) rotate(${(plane?.hdg ?? plane?.track ?? 0) - scene.current.look.az})`} fill="var(--ink)" stroke="var(--bg)" stroke-width="2" stroke-linejoin="round" />`}
        ${tags.map((t, i) => html`<path key=${`to${i}`} d=${`M${t.x} ${t.y}L${t.tx} ${t.ty}`} stroke="var(--bad)" stroke-width="2" />`)}
        ${tags.map((t, i) => html`<g key=${`low${i}`} class="pick3d low" tabindex="0" role="button" aria-label=${t.message} ...${press(() => t.sel && select(t.sel))}><title>${t.message}</title>
          <rect x=${t.tx - 44} y=${t.ty - 22} width="88" height="44" fill="transparent" /><rect x=${t.tx - 42} y=${t.ty - 13} width="84" height="26" rx="6" fill="var(--bg)" stroke="var(--bad)" stroke-width="2" /><text x=${t.tx} y=${t.ty + 5} text-anchor="middle">! Too low</text></g>`)}
      </svg>
      <div class="corner">${corner}${live && html`<button class="iconbtn north" aria-label="Turn north up" title="Turn north up" onClick=${() => scene.current.turn(-az, 0)}><svg viewBox="0 0 24 24" aria-hidden="true"><g transform=${`rotate(${(-az).toFixed(1)} 12 12)`}><path d="M12 2.5l4.5 9.5h-9z" fill="var(--ink)" /><path d="M12 21.5l4.5-9.5h-9z" fill="none" stroke="var(--ink)" stroke-width="1.5" /></g></svg><span aria-hidden="true">N</span></button>`}
        ${live && sun && html`<button class="iconbtn" aria-pressed=${day} aria-label="Sun and clouds" title=${`Sun and clouds, as in Scene. ${sunWords(sun)}`} onClick=${() => setPref('sky3d', !day)}><${Icon} name="cloud" /></button>`}</div>
      ${live && plane && html`<div class="fly3d small"><p><b>Flying</b>${plane.phase ? ` ${plane.phase}` : ''}, ${Math.round(plane.alt_ft ?? 0).toLocaleString()} ft</p><button aria-pressed=${following} onClick=${() => { free(); scene.current.follow(!following); setFollow(!following); }}><${Icon} name="plane" />${following ? 'Following' : 'Follow'}</button></div>`}
      ${card && html`<div class="shotcam" role="group" aria-label="What the shot's camera sees"><div class="pane" ref=${pane} role="img" aria-label="About what the camera sees">${!now3d && html`<p class="small">This camera is a part of the aircraft: it can't be shown here.</p>`}</div>
        <div><button class="iconbtn" aria-label=${playing ? 'Pause' : 'Play the shot'} title=${playing ? 'Pause' : 'Play the shot'} onClick=${() => setPlaying(!playing)}><${Icon} name=${playing ? 'pause' : 'play'} /></button>
          <input type="range" min="0" max="1" step="0.01" value=${u} aria-label="Moment of the shot" aria-valuetext=${`${Math.round(u * shot.sec)} of ${Math.round(shot.sec)} seconds`} onInput=${(e) => { setPlaying(false); setU(+e.target.value); }} /><span class="small" aria-hidden="true">${Math.round(u * shot.sec)} s</span></div></div>`}
      ${broken ? html`<div class="v3dnote" role="status"><p><b>${broken[0]}</b></p><p class="soft">${broken[1]}</p>${why !== 'none' && html`<button onClick=${() => { drawn.current = null; setTries(tries + 1); }}>Try again</button>`}</div>`
        : !live && html`<div class="v3dnote" role="status"><p>${error ? html`<b>The ground heights can't be fetched now</b>` : 'Getting the ground heights'}</p>${error && html`<p class="soft">It tries again by itself. The map shows the same route.</p>`}</div>`}
      ${live && waiting && html`<p class="v3dstate small" role="status">${error ? 'The ground around the new route can\'t be fetched now' : 'Getting the ground around the new route'}</p>`}</div>
    ${!big && told.map((m) => html`<p class="small bad withicon v3dtold"><${Icon} name="alert" /><span>${m.message}</span></p>`)}
    ${live && html`<p class="credit">${sun && (day || card) && html`<span>${sunWords(sun, to)}, ${clockAt}${at0.sure ? '' : ' (time zone estimated)'}.${sc.weather ? '' : ' Live weather: its clouds can\'t be shown.'} </span>`}${flown.length > 1 && html`<span>${(prefs.theme === 'system' || !prefs.theme ? dark : prefs.theme === 'dark') ? 'White' : 'Dark'} line: as ${plane ? 'it flies' : 'last flown'}. </span>`}${!big && unsure && html`<b>Dashed red</b>: may be too low, but the runway is only estimated. `}${big ? 'Ground, approximate: ' : 'The relief is approximate: the warnings come from a closer check. Ground: '}<a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">Mapzen terrain tiles and their sources</a></p>`}</div>`;
}

const clampWheel = (e) => Math.max(-240, Math.min(240, e.deltaY * (e.deltaMode ? 33 : 1) * (e.ctrlKey ? 5 : 1)));
