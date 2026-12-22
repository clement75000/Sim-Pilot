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
const remembered = () => { try { return localStorage.getItem('map') in LAYERS ? localStorage.getItem('map') : 'terrain'; } catch { return 'terrain'; } };

export function MapView({ ed, sel, select, addPoint, legIndex }) {
  const [box, w] = useWidth();
  const svg = useRef(), drag = useRef(null), fitted = useRef(null);
  const [view, setView] = useState(null);
  const [layer, setLayer] = useState(remembered);
  const [adding, setAdding] = useState(false);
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
    const z = Math.max(2, Math.min(L.max, v.z + d)), g = geo(x + cx - w / 2, y + cy - h / 2, v.z), [gx, gy] = px(...g, z);
    const [lat, lon] = geo(gx - x + w / 2, gy - y + h / 2, z);
    setView({ z, lat, lon });
  };
  const live = useRef();
  live.current = { zoom, wheel: live.current?.wheel ?? 0 };
  useEffect(() => { // not passive, so the page doesn't scroll as well
    const el = svg.current, on = (e) => {
      e.preventDefault();
      if (e.timeStamp - live.current.wheel < 120) return;
      live.current.wheel = e.timeStamp;
      const b = el.getBoundingClientRect();
      live.current.zoom(e.deltaY < 0 ? 1 : -1, e.clientX - b.left, e.clientY - b.top);
    };
    el.addEventListener('wheel', on, { passive: false });
    return () => el.removeEventListener('wheel', on);
  }, []);

  const local = (e) => { const b = svg.current.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  const down = (e, spot) => {
    e.stopPropagation();
    svg.current.setPointerCapture(e.pointerId);
    const [x, y] = local(e);
    drag.current = { x, y, cx, cy, spot, moved: false };
    if (spot) select(spot.sel);
  };
  const move = (e) => {
    const d = drag.current;
    if (!d) return;
    const [x, y] = local(e);
    if (!d.moved && Math.hypot(x - d.x, y - d.y) < 4) return;
    d.moved = true;
    if (d.spot) { const [lat, lon] = from(x, y); ed.edit((s) => Object.assign(d.spot.get(s), { lat, lon }), `move-${d.spot.key}`); }
    else { const [lat, lon] = geo(d.cx - (x - d.x), d.cy - (y - d.y), v.z); setView({ ...v, lat, lon }); }
  };
  const up = (e) => {
    const d = drag.current;
    drag.current = null;
    if (d?.moved) ed.lastKey = null;
    else if (d && !d.spot && adding) addPoint(...from(...local(e)));
  };

  const tiles = [];
  if (L.url && view) {
    const n = 2 ** v.z;
    for (let y = Math.max(0, Math.floor((cy - h / 2) / SIZE)); y <= Math.min(n - 1, Math.floor((cy + h / 2) / SIZE)); y++)
      for (let x = Math.floor((cx - w / 2) / SIZE); x <= Math.floor((cx + w / 2) / SIZE); x++)
        tiles.push(html`<image key=${`${layer}/${v.z}/${x}/${y}`} href=${L.url(v.z, ((x % n) + n) % n, y)} x=${x * SIZE - cx + w / 2} y=${y * SIZE - cy + h / 2} width=${SIZE + 0.5} height=${SIZE + 0.5} onLoad=${(e) => { e.target.style.display = ''; }} onError=${(e) => { e.target.style.display = 'none'; }} />`);
  }
  const marks = sc.legs.flatMap((l, i) => l.do === 'route' ? (l.points ?? []).map((p, n) => ({ p, name: p.name ?? String(n), key: `${i}.${n}`, sel: { kind: 'leg', i, p: n }, get: (s) => s.legs[i].points[n] }))
    : l.do === 'orbit' ? [{ p: l, name: 'Orbit', key: `${i}`, ring: l.radius_m, sel: { kind: 'leg', i }, get: (s) => s.legs[i] }] : []).filter((m) => Number.isFinite(m.p.lat) && Number.isFinite(m.p.lon));
  const metres = (156543.03 * Math.cos((v.lat * Math.PI) / 180)) / 2 ** v.z;
  const bar = [100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000, 500000, 1000000].find((m) => m / metres > 60) ?? 2000000;

  return html`<div class="mapbox"><div class="mapbar">
      <button aria-pressed=${adding} class=${adding ? 'go' : ''} onClick=${() => setAdding(!adding)}><${Icon} name=${adding ? 'check' : 'pin'} />${adding ? 'Done adding' : 'Add waypoints'}</button>
      <button onClick=${fit}><${Icon} name="fit" />Whole route</button>
      <button class="iconbtn" aria-label="Zoom out" title="Zoom out" onClick=${() => zoom(-1)}><${Icon} name="minus" /></button><button class="iconbtn" aria-label="Zoom in" title="Zoom in" onClick=${() => zoom(1)}><${Icon} name="plus" /></button>
      <select class="push" aria-label="Map background" value=${layer} onChange=${(e) => { setLayer(e.target.value); try { localStorage.setItem('map', e.target.value); } catch { /* only a convenience */ } }}>
        ${Object.entries(LAYERS).map(([k, l]) => html`<option value=${k} selected=${k === layer}>${l.name}</option>`)}</select></div>
    ${adding && html`<p class="small" style=${{ padding: '8px' }}>Click the map to add a waypoint ${legIndex === null ? 'in a new route' : 'at the end of the selected route'}.</p>`}
    <div ref=${box}><svg ref=${svg} class=${`map${adding ? ' add' : ''}`} role="group" aria-label="Map of the route" onPointerDown=${(e) => down(e)} onPointerMove=${move} onPointerUp=${up} onPointerCancel=${() => { drag.current = null; }}>
      ${tiles}
      ${(r?.runways ?? []).map((k) => { const [a, b] = [at(...k.a), at(...k.b)]; return html`<line x1=${a[0]} y1=${a[1]} x2=${b[0]} y2=${b[1]} stroke="var(--ink)" stroke-width="6" stroke-dasharray=${k.guess ? '4 3' : null} />`; })}
      ${r?.samples?.length > 1 && html`<polyline points=${r.samples.map((s) => at(s.lat, s.lon).map((n) => n.toFixed(1)).join(',')).join(' ')} fill="none" stroke="var(--mag)" stroke-width="3" />`}
      ${Number.isFinite(place.lat) && !r?.runways?.length && (() => { const [x, y] = at(place.lat, place.lon); return html`<circle cx=${x} cy=${y} r="7" fill="var(--bg)" stroke="var(--ink)" stroke-width="3" /><text class="b" x=${x + 12} y=${y + 4}>${place.name}</text>`; })()}
      ${marks.map((m) => { const [x, y] = at(m.p.lat, m.p.lon), on = sel?.kind === 'leg' && sel.i === m.sel.i && sel.p === m.sel.p; return html`<g key=${m.key} class="mk" onPointerDown=${(e) => down(e, m)}>
        <circle cx=${x} cy=${y} r="20" fill="transparent" /><path d=${`M${x} ${y - 9}l9 9l-9 9l-9-9z`} fill=${on ? 'var(--mag)' : 'var(--bg)'} stroke="var(--mag)" stroke-width="3" /><text class="b" x=${x + 14} y=${y - 8}>${m.name}</text></g>`; })}
      <path d=${`M14 ${h - 22}v8h${bar / metres}v-8`} fill="none" stroke="var(--ink)" stroke-width="2" /><text x="18" y=${h - 22}>${bar >= 1000 ? `${bar / 1000} km` : `${bar} m`}</text>
    </svg></div>${L.credit && html`<p class="credit">${L.credit}</p>`}</div>`;
}
