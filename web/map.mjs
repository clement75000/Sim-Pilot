// The route from above, on map tiles. Without tiles it still shows and edits the route.
import { html, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { useWidth } from './parts.mjs';
import { Icon } from './shell.mjs';

const SIZE = 256;
const px = (lat, lon, z) => { const n = SIZE * 2 ** z, s = Math.sin((Math.max(-85, Math.min(85, lat)) * Math.PI) / 180); return [((lon + 180) / 360) * n, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n]; };
const geo = (x, y, z) => { const n = SIZE * 2 ** z; return [(Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / n))) * 180) / Math.PI, (((x / n) * 360 + 360) % 360) - 180]; };
export const LAYERS = {
  terrain: { name: 'Terrain map', max: 17, url: (z, x, y) => `https://${'abc'[(x + y) % 3]}.tile.opentopomap.org/${z}/${x}/${y}.png`, credit: html`Map data: © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, SRTM. Map style: © <a href="https://opentopomap.org">OpenTopoMap</a> (CC-BY-SA)` },
  streets: { name: 'Street map', max: 19, url: (z, x, y) => `https://tile.openstreetmap.org/${z}/${x}/${y}.png`, credit: html`© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors` },
  none: { name: 'No map', max: 19 },
};
// Where to put each name so that none covers another, a marker or the aircraft: the first free spot around its
// marker, the selected one first. A name with no room is left out; its marker still tells it on hover.
const SPOTS = [[14, 4, 'start'], [-14, 4, 'end'], [0, -15, 'middle'], [0, 25, 'middle'], [12, -9, 'start'], [12, 19, 'start'], [-12, -9, 'end'], [-12, 19, 'end'],
  [24, 4, 'start'], [-24, 4, 'end'], [0, -26, 'middle'], [0, 36, 'middle']];
const hits = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
export function placeNames(items, taken = []) {
  const used = [...taken, ...items.map((m) => [m.x - 10, m.y - 10, m.x + 10, m.y + 10])];
  return items.map((m, i) => {
    const wide = m.name.length * 8.4 + 2, own = used[taken.length + i];
    const box = ([dx, dy, a]) => { const x0 = m.x + dx - (a === 'end' ? wide : a === 'middle' ? wide / 2 : 0); return [x0, m.y + dy - 12, x0 + wide, m.y + dy + 3]; };
    let spot = SPOTS.find((p) => { const b = box(p); return !used.some((u) => u !== own && hits(b, u)); });
    if (!spot && m.always) spot = SPOTS[0];
    if (!spot) return null;
    used.push(box(spot));
    return { x: m.x + spot[0], y: m.y + spot[1], anchor: spot[2] };
  });
}
const PLANE = 'M0-14l2 3v7l11 6v3l-11-3v7l4 3v2l-6-1-6 1v-2l4-3v-7l-11 3v-3l11-6v-7z';

const remembered = () => { try { return localStorage.getItem('map') in LAYERS ? localStorage.getItem('map') : 'terrain'; } catch { return 'terrain'; } };

/** With `watch`, the map only follows the aircraft: it pans and zooms, and the plan can't be changed from it. */
export function MapView({ ed, sel, select, addPoint, legIndex, watch = false }) {
  const [box, w] = useWidth();
  const svg = useRef(), drag = useRef(null), fitted = useRef(null);
  const [view, setView] = useState(null);
  const [layer, setLayer] = useState(remembered);
  const [adding, setAdding] = useState(false);
  const [follow, setFollow] = useState(watch), plane = ed.plane, trail = { current: ed.trail ?? [] };
  const fingers = useRef(new Map()), pinch = useRef(null);
  const h = svg.current?.clientHeight || 480;
  const sc = ed.scenario, r = ed.result, L = LAYERS[layer], place = sc.place ?? {};

  const spots = () => {
    const out = (r?.samples ?? []).map((s) => [s.lat, s.lon]);
    for (const l of sc.legs) { for (const p of l.points ?? []) if (Number.isFinite(p.lat)) out.push([p.lat, p.lon]); if (l.do === 'orbit' && Number.isFinite(l.lat)) out.push([l.lat, l.lon]); }
    if (Number.isFinite(place.lat)) out.push([place.lat, place.lon]);
    return out;
  };
  const fit = () => {
    const all = spots();
    if (!all.length) return setView({ z: 2, lat: 30, lon: 0 });
    for (let z = 13; z >= 1; z--) {
      const q = all.map(([a, b]) => px(a, b, z)), xs = q.map((p) => p[0]), ys = q.map((p) => p[1]);
      const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
      if ((x1 - x0 < w - 90 && y1 - y0 < h - 90) || z === 1) { const [lat, lon] = geo((x0 + x1) / 2, (y0 + y1) / 2, z); return setView({ z, lat, lon }); }
    }
  };
  // Once when the first positions are there, and again for another place.
  const key = `${place.lat},${place.lon}`;
  useEffect(() => { if (r && fitted.current !== key) { fitted.current = key; fit(); } }, [r, key, w]);

  const v = view ?? { z: 2, lat: 30, lon: 0 }, [cx, cy] = px(v.lat, v.lon, v.z);
  const at = (lat, lon) => { const [x, y] = px(lat, lon, v.z); return [x - cx + w / 2, y - cy + h / 2]; };
  const from = (x, y) => geo(x + cx - w / 2, y + cy - h / 2, v.z).map((n) => +n.toFixed(5));
  const zoom = (d, x = w / 2, y = h / 2) => {
    const z = Math.max(2, Math.min(L.max, Number.isInteger(d) ? Math.round(v.z + d) : v.z + d)), g = geo(x + cx - w / 2, y + cy - h / 2, v.z), [gx, gy] = px(...g, z);
    const [lat, lon] = geo(gx - x + w / 2, gy - y + h / 2, z);
    setView({ z, lat, lon });
  };
  const live = useRef();
  live.current = { zoom, wheel: live.current?.wheel ?? 0 };
  useEffect(() => { // not passive, so the page doesn't scroll as well
    const el = svg.current, on = (e) => {
      e.preventDefault();
      const b0 = el.getBoundingClientRect();
      if (e.ctrlKey) return live.current.zoom(-e.deltaY / 100, e.clientX - b0.left, e.clientY - b0.top); // a touchpad pinch: smooth
      if (e.timeStamp - live.current.wheel < 120) return;
      live.current.wheel = e.timeStamp;
      const b = el.getBoundingClientRect();
      live.current.zoom(e.deltaY < 0 ? 1 : -1, e.clientX - b.left, e.clientY - b.top);
    };
    el.addEventListener('wheel', on, { passive: false });
    return () => el.removeEventListener('wheel', on);
  }, []);

  useEffect(() => { if (follow && plane && view) setView((x) => ({ ...x, lat: plane.lat, lon: plane.lon })); }, [plane, follow]);
  useEffect(() => { if (!plane) setFollow(false); }, [!plane]);

  const local = (e) => { const b = svg.current.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  // Two fingers zoom and pan together; the place under them stays under them.
  const pair = () => { const [a, b] = [...fingers.current.values()]; return { d: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, mid: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] }; };
  const down = (e, spot) => {
    e.stopPropagation();
    svg.current.setPointerCapture(e.pointerId);
    const [x, y] = local(e);
    fingers.current.set(e.pointerId, [x, y]);
    if (fingers.current.size === 2) {
      if (drag.current?.moved) ed.lastKey = null;
      drag.current = null;
      const { d, mid } = pair();
      pinch.current = { d, z: v.z, g: geo(mid[0] + cx - w / 2, mid[1] + cy - h / 2, v.z) };
      setFollow(false);
      return;
    }
    if (fingers.current.size > 2 || pinch.current) return;
    drag.current = { x, y, cx, cy, spot, moved: false };
    if (spot) select(spot.sel);
  };
  const lift = (e) => {
    fingers.current.delete(e.pointerId);
    if (pinch.current) { if (fingers.current.size < 2) pinch.current = null; drag.current = null; return true; }
    return false;
  };
  const move = (e) => {
    if (fingers.current.has(e.pointerId)) fingers.current.set(e.pointerId, local(e));
    const q = pinch.current;
    if (q && fingers.current.size === 2) {
      const { d, mid } = pair(), z = Math.max(2, Math.min(L.max, q.z + Math.log2(d / q.d))), [gx, gy] = px(...q.g, z);
      const [lat, lon] = geo(gx - mid[0] + w / 2, gy - mid[1] + h / 2, z);
      return setView({ z, lat, lon });
    }
    const d = drag.current;
    if (!d) return;
    const [x, y] = local(e);
    if (!d.moved && Math.hypot(x - d.x, y - d.y) < 4) return;
    d.moved = true;
    if (d.spot) { const [lat, lon] = from(x, y); ed.edit((s) => Object.assign(d.spot.get(s), { lat, lon }), `move-${d.spot.key}`); }
    else { const [lat, lon] = geo(d.cx - (x - d.x), d.cy - (y - d.y), v.z); setView({ ...v, lat, lon }); setFollow(false); }
  };
  const up = (e) => {
    if (lift(e)) return;
    const d = drag.current;
    drag.current = null;
    if (d?.moved) ed.lastKey = null;
    else if (d && !d.spot && adding) addPoint(...from(...local(e)));
  };

  const tiles = [];
  if (L.url && view) { // tiles of the nearest whole zoom, scaled between two
    const tz = Math.max(0, Math.min(L.max, Math.round(v.z))), n = 2 ** tz, t = SIZE * 2 ** (v.z - tz);
    for (let y = Math.max(0, Math.floor((cy - h / 2) / t)); y <= Math.min(n - 1, Math.floor((cy + h / 2) / t)); y++)
      for (let x = Math.floor((cx - w / 2) / t); x <= Math.floor((cx + w / 2) / t); x++)
        tiles.push(html`<image key=${`${layer}/${tz}/${x}/${y}`} href=${L.url(tz, ((x % n) + n) % n, y)} x=${x * t - cx + w / 2} y=${y * t - cy + h / 2} width=${t + 0.5} height=${t + 0.5} onLoad=${(e) => { e.target.style.display = ''; }} onError=${(e) => { e.target.style.display = 'none'; }} />`);
  }
  const marks = sc.legs.flatMap((l, i) => l.do === 'route' ? (l.points ?? []).map((p, n) => ({ p, name: p.name ?? String(n), key: `${i}.${n}`, sel: { kind: 'leg', i, p: n }, get: (s) => s.legs[i].points[n] }))
    : l.do === 'orbit' ? [{ p: l, name: 'Orbit', key: `${i}`, ring: l.radius_m, sel: { kind: 'leg', i }, get: (s) => s.legs[i] }] : []).filter((m) => Number.isFinite(m.p.lat) && Number.isFinite(m.p.lon));
  const dots = marks.map((m) => { const [x, y] = at(m.p.lat, m.p.lon); return { ...m, x, y, on: sel?.kind === 'leg' && sel.i === m.sel.i && sel.p === m.sel.p }; });
  const pp = plane && at(plane.lat, plane.lon);
  const order = dots.map((m, i) => i).sort((a, b) => dots[b].on - dots[a].on);
  const home = Number.isFinite(place.lat) && !r?.runways?.length ? at(place.lat, place.lon) : null;
  const taken = [pp && [pp[0] - 16, pp[1] - 16, pp[0] + 16, pp[1] + 16], home && [home[0] - 9, home[1] - 9, home[0] + 14 + (place.name ?? '').length * 8.4, home[1] + 9]].filter(Boolean);
  const placed = placeNames(order.map((i) => ({ x: dots[i].x, y: dots[i].y, name: dots[i].name, always: dots[i].on })), taken);
  const names = []; order.forEach((i, k) => { names[i] = placed[k]; });
  const metres = (156543.03 * Math.cos((v.lat * Math.PI) / 180)) / 2 ** v.z;
  const bar = [100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000, 500000, 1000000].find((m) => m / metres > 60) ?? 2000000;

  return html`<div class="mapbox"><div class="mapbar">
      ${!watch && html`<button aria-pressed=${adding} class=${adding ? 'go' : ''} onClick=${() => setAdding(!adding)}><${Icon} name=${adding ? 'check' : 'pin'} />${adding ? 'Done adding' : 'Add waypoints'}</button>`}
      <button onClick=${() => { setFollow(false); fit(); }}><${Icon} name="fit" />Whole route</button>
      ${plane && html`<button onClick=${() => setView({ ...v, lat: plane.lat, lon: plane.lon })}><${Icon} name="plane" />Centre on aircraft</button>`}
      ${plane && html`<button aria-pressed=${follow} class=${follow ? 'go' : ''} onClick=${() => setFollow(!follow)}><${Icon} name="eye" />${follow ? 'Following' : 'Follow aircraft'}</button>`}
      <button class="iconbtn" aria-label="Zoom out" title="Zoom out" onClick=${() => zoom(-1)}><${Icon} name="minus" /></button><button class="iconbtn" aria-label="Zoom in" title="Zoom in" onClick=${() => zoom(1)}><${Icon} name="plus" /></button>
      <select class="push" aria-label="Map background" value=${layer} onChange=${(e) => { setLayer(e.target.value); try { localStorage.setItem('map', e.target.value); } catch { /* only a convenience */ } }}>
        ${Object.entries(LAYERS).map(([k, l]) => html`<option value=${k} selected=${k === layer}>${l.name}</option>`)}</select></div>
    ${plane && html`<p class="small live" aria-live="off"><b>Flying</b>${plane.phase ? ` ${plane.phase}` : ''}, ${Math.round(plane.alt_ft ?? 0).toLocaleString()} ft, ${Math.round(plane.gs ?? 0)} kt</p>`}
    ${adding && html`<p class="small" style=${{ padding: '8px' }}>Click the map to add a waypoint ${legIndex === null ? 'in a new route' : 'at the end of the selected route'}.</p>`}
    <div ref=${box}><svg ref=${svg} class=${`map${adding ? ' add' : ''}`} role="group" aria-label="Map of the route" onPointerDown=${(e) => down(e)} onPointerMove=${move} onPointerUp=${up} onPointerCancel=${(e) => { lift(e); drag.current = null; }}>
      ${tiles}
      ${(r?.runways ?? []).map((k) => { const [a, b] = [at(...k.a), at(...k.b)]; return html`<line x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]} stroke="var(--ink)" stroke-width="6" stroke-dasharray=${k.guess ? '4 3' : null} />`; })}
      ${r?.samples?.length > 1 && html`<polyline points=${r.samples.map((s) => at(s.lat, s.lon).map((n) => n.toFixed(1)).join(',')).join(' ')} fill="none" stroke="var(--mag)" stroke-width="3" />`}
      ${Number.isFinite(place.lat) && !r?.runways?.length && (() => { const [x, y] = at(place.lat, place.lon); return html`<circle cx=${x} cy=${y} r="7" fill="var(--bg)" stroke="var(--ink)" stroke-width="3" /><text class="b" x=${x + 12} y=${y + 4}>${place.name}</text>`; })()}
      ${dots.map((m, i) => { const { x, y, on } = m, n = names[i]; return html`<g key=${m.key} class=${watch ? null : 'mk'} onPointerDown=${(e) => down(e, watch ? undefined : m)}><title>${m.name}</title>
        <circle cx=${x} cy=${y} r="20" fill="transparent" /><path d=${`M${x} ${y - 9}l9 9l-9 9l-9-9z`} fill=${on ? 'var(--mag)' : 'var(--bg)'} stroke="var(--mag)" stroke-width="3" />${n && html`<text class="b" x=${n.x} y=${n.y} text-anchor=${n.anchor}>${m.name}</text>`}</g>`; })}
      ${trail.current.length > 1 && html`<polyline points=${trail.current.map((p) => at(...p).map((k) => k.toFixed(1)).join(',')).join(' ')} fill="none" stroke="var(--ink)" stroke-width="2" stroke-dasharray="5 4" />`}
      ${pp && html`<g class="plane" role="img" aria-label=${`The aircraft, ${Math.round(plane.alt_ft ?? 0)} ft, ${Math.round(plane.gs ?? 0)} kt`}><title>${plane.phase ?? 'Flying'}</title>
        <path d=${PLANE} transform=${`translate(${pp[0].toFixed(1)} ${pp[1].toFixed(1)}) rotate(${plane.hdg ?? plane.track ?? 0})`} fill="var(--ink)" stroke="var(--bg)" stroke-width="2" stroke-linejoin="round" /></g>`}
      <path d=${`M14 ${h - 22}v8h${bar / metres}v-8`} fill="none" stroke="var(--ink)" stroke-width="2" /><text x="18" y=${h - 22}>${bar >= 1000 ? `${bar / 1000} km` : `${bar} m`}</text>
    </svg></div>${L.credit && html`<p class="credit">${L.credit}</p>`}</div>`;
}
