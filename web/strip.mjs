// The timeline: terrain, planned path, legs and shots on one time axis.
import { html, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { filmStatus, reorder, TAKEN } from './editor.mjs';
import { clock, cueName, ft, legName } from './words.mjs';
import { useWidth } from './parts.mjs';
import { Icon, Segments, setPref, useMedia, usePrefs } from './shell.mjs';

// Where each lane sits. Compact keeps the path and the shots, and leaves out the legs, names and scale.
const LAYOUT = {
  full: { top: 34, base: 214, legs: 222, shots: 258, tall: 34, text: 318, h: 330 },
  compact: { top: 10, base: 52, legs: null, shots: 58, tall: 22, text: null, h: 86 },
};
const MODES = [['full', 'Full'], ['compact', 'Compact'], ['hidden', 'Hide']];

/** How tall the timeline is: chosen once for every flight, compact on phones and short screens until then. */
function useMode() {
  const prefs = usePrefs(), small = useMedia('(max-width: 719px), (max-height: 859px)');
  return [prefs.timeline ?? (small ? 'compact' : 'full'), (v) => setPref('timeline', v)];
}

export function Strip(props) {
  const [chosen, setMode] = useMode(), mode = props.docked ? 'compact' : chosen; // under the large view, without its bar
  const [zoom, setZoom] = useState(1);
  const ready = mode !== 'hidden' && props.ed.result?.samples?.length > 0;
  const film = props.ed.film, taken = filmStatus(film, props.ed.scenario.shots) ?? [], tally = {};
  for (const x of taken) tally[x.k] = (tally[x.k] ?? 0) + 1;
  return html`<section class="stripbox" aria-label="Timeline" data-mode=${mode}>
    ${!props.docked && html`<div class="stripbar"><b class="small soft">Timeline</b>
      <${Segments} label="Timeline size" value=${mode} options=${MODES} set=${setMode} />
      ${ready && html`<span class="zoom"><button class="iconbtn" aria-label="Zoom out" title="Zoom out" disabled=${zoom <= 1} onClick=${() => setZoom(Math.max(1, zoom / 1.6))}><${Icon} name="minus" /></button>
        <button class="iconbtn" aria-label="Zoom in" title="Zoom in" disabled=${zoom > 9} onClick=${() => setZoom(zoom * 1.6)}><${Icon} name="plus" /></button></span>`}
      ${ready && taken.length > 0 && html`<span class="tally small" role="status"><b>${film.now ? 'Recording now:' : 'So far:'}</b>${Object.keys(TAKEN).filter((k) => tally[k]).map((k) => html`<span><span class=${`st ${TAKEN[k][0]}`} aria-hidden="true">${TAKEN[k][1]}</span>${tally[k]} ${TAKEN[k][3]}</span>`)}</span>`}</div>`}
    ${mode !== 'hidden' && html`<${Lanes} ...${props} L=${LAYOUT[mode]} zoom=${zoom} />`}</section>`;
}

const GAP = 3, MAX_ROWS = 3;

/**
 * Places the shots so that none hides another: a shot that would cover the one before it goes on a
 * row below, up to three rows. Each shot is then given its own stretch of its row to be picked in,
 * cut halfway to its neighbours, so a tap always lands on the nearest shot and never on one beneath.
 */
function shotRows(timed, shots, X, width, tall) {
  const blocks = [];
  timed.forEach((s, i) => {
    const t = s.t0 ?? s.want;
    if (shots[i] && t !== null) blocks.push({ i, t, x: X(t), w: Math.max(9, width(s.sec) - 1) });
  });
  blocks.sort((p, q) => p.x - q.x);
  const ends = [];
  for (const k of blocks) {
    let row = ends.findIndex((e) => e + 2 <= k.x);
    if (row < 0) row = ends.length < MAX_ROWS ? ends.length : ends.indexOf(Math.min(...ends));
    k.row = row;
    ends[row] = Math.max(ends[row] ?? -Infinity, k.x + k.w);
  }
  const rows = Math.max(1, ends.length), rowH = rows === 1 ? tall : Math.round(tall * 0.6);
  for (let row = 0; row < rows; row++) {
    const line = blocks.filter((k) => k.row === row), mid = (k) => k.x + k.w / 2;
    line.forEach((k, n) => {
      const before = line[n - 1], after = line[n + 1];
      k.a = before ? Math.max(k.x - 6, (mid(before) + mid(k)) / 2) : k.x - 6;
      k.b = after ? Math.min(k.x + k.w + 6, (mid(k) + mid(after)) / 2) : k.x + k.w + 6;
      if (k.b - k.a < 4) { const c = mid(k); k.a = c - 2; k.b = c + 2; }
    });
  }
  return { blocks, rows, rowH };
}

function Lanes({ ed, sel, select, L, zoom }) {
  const { top: TOP, base: BASE, h: H } = L;
  const [box, width] = useWidth();
  const drag = useRef(null);
  const [, again] = useState(0);
  const r = ed.result;
  const sc = ed.scenario;

  // Keep the selected shot in view when zoomed in.
  useEffect(() => {
    const el = box.current?.querySelector('[data-on=true]');
    if (zoom > 1 && el && !drag.current) el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [sel, zoom]);

  if (!r?.samples?.length)
    return html`<div ref=${box} class="stripscroll"></div>
      <p class="soft" style=${{ padding: L.text ? '40px 16px' : '12px 16px' }}>${!r ? 'Working out the flight' : sc.legs.length ? 'The timeline appears once every leg is complete.' : 'The flight appears here once it has a place, a start and a first leg.'}</p>`;

  const W = Math.max(width, 320) * zoom, total = Math.max(r.seconds, 1), X = (t) => 16 + (t / total) * (W - 90);
  const all = r.samples.flatMap((s) => [s.alt_ft, s.ground_ft ?? s.alt_ft]).concat(r.waypoints.map((w) => w.alt_ft));
  const lo = Math.min(...all), hi = Math.max(...all);
  // The scale must not move under the pointer while a waypoint is dragged.
  const scale = drag.current?.scale ?? { lo: lo - Math.max(150, (hi - lo) * 0.05), hi: hi + Math.max(500, (hi - lo) * 0.15) };
  const Y = (f) => BASE - ((f - scale.lo) / (scale.hi - scale.lo)) * (BASE - TOP);
  const known = r.samples.filter((s) => s.ground_ft !== null);
  const ground = known.map((s) => `${X(s.t).toFixed(1)},${Y(s.ground_ft).toFixed(1)}`);
  const land = known.map((s) => s.ground_ft), g0 = Math.min(...land), g1 = Math.max(...land);
  const step = [100, 200, 500, 1000, 2000, 5000].find((s) => (scale.hi - scale.lo) / s <= 6) ?? 10000;
  const lines = [];
  if (L.text) for (let f = Math.ceil(scale.lo / step) * step; f < scale.hi; f += step) lines.push(f || 0);
  const bad = r.problems.filter((p) => p.t !== null && /^legs|^shots/.test(p.at));
  const minutes = [60, 120, 300, 600, 1200].find((m) => (total / m) * 70 < W) ?? 3600;

  const down = (e, what) => {
    e.preventDefault();
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    e.currentTarget.focus({ preventScroll: true });
    drag.current = { ...what, x: e.clientX, y: e.clientY, scale, moved: false };
    select(what.sel);
  };
  const move = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    d.moved = true;
    d.drop?.(dx, dy);
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    if (d?.moved) { d.end?.(); ed.lastKey = null; }
    again((n) => n + 1);
  };
  const setAlt = (w, f) => {
    const [, leg, n] = /legs\[(\d+)\]\.points\[(\d+)\]/.exec(w.at);
    ed.edit((s) => { s.legs[leg].points[n].alt_ft = Math.max(0, Math.min(40000, Math.round(f / 50) * 50)); }, `alt-${w.at}`);
  };
  const setDelay = (i, sec) => ed.edit((s) => { s.shots[i].delaySec = Math.max(0, Math.round(sec)); }, `delay-${sc.shots[i].name}`);
  const settle = (name) => {
    let to;
    ed.lastAt = Date.now(); // one step to undo with the drag
    ed.edit((s) => { to = reorder(s, s.shots.findIndex((x) => x.name === name), ed.result.cues); }, `delay-${name}`);
    if (to !== undefined) select({ kind: 'shot', i: to });
  };
  const taken = [];
  const shotSel = sel?.kind === 'shot' ? sel.i : -1;
  const picked = r.shots[shotSel];
  const filmed = filmStatus(ed.film, sc.shots);
  const { blocks, rows, rowH } = shotRows(r.shots, sc.shots, X, (sec) => (sec / total) * (W - 90), L.tall);
  const extra = rows * rowH + (rows - 1) * GAP - L.tall, textY = L.text && L.text + extra;

  return html`<div class="stripscroll" ref=${box}>
    <svg class="strip" width=${W} height=${H + extra} role="group" aria-label="Timeline of the flight" onPointerMove=${move} onPointerUp=${up} onPointerCancel=${up}>
      <defs><clipPath id="land"><polygon points=${`${X(known[0]?.t ?? 0)},${BASE} ${ground.join(' ')} ${X(known.at(-1)?.t ?? 0)},${BASE}`} /></clipPath>
        <pattern id="unknown" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="2" height="8" fill="var(--line)" /></pattern></defs>
      ${lines.map((f) => html`<g key=${f}><line x1="16" x2=${W - 70} y1=${Y(f)} y2=${Y(f)} stroke="var(--line)" stroke-width=".7" /><text class="s" x=${W - 64} y=${Y(f) + 4}>${ft(f)} ft</text></g>`)}
      ${known.length > 1 && html`<g clip-path="url(#land)"><rect width=${W} height=${BASE} fill="var(--low)" />
        ${g1 - g0 > 600 && html`<rect width=${W} height=${Y(g0 + (g1 - g0) * 0.35)} fill="var(--mid)" /><rect width=${W} height=${Y(g0 + (g1 - g0) * 0.7)} fill="var(--high)" />`}</g>
        <polyline points=${ground.join(' ')} fill="none" stroke="var(--ink)" stroke-width="1.5" />`}
      ${known.length < r.samples.length && html`<rect x="16" y=${BASE - 14} width=${X(total) - 16} height="14" fill="url(#unknown)" />`}
      ${bad.map((p) => html`<rect x=${X(p.t) - 14} y=${L.text ? TOP - 20 : 0} width="28" height=${L.text ? BASE - TOP + 20 : BASE} fill="var(--bad)" opacity=".18" />`)}
      <polyline points=${r.samples.map((s) => `${X(s.t).toFixed(1)},${Y(s.alt_ft).toFixed(1)}`).join(' ')} fill="none" stroke="var(--mag)" stroke-width="2.5" />
      ${r.waypoints.map((w, i) => {
        const x = X(w.t), y = Y(w.alt_ft), name = `${w.name}${w.edit ? ` ${ft(w.alt_ft)}` : ''}`, half = name.length * 4.2;
        // Above its point, or higher when another name is there; left out when there is no room at all.
        const ty = !L.text ? undefined : [16, 32, 48].map((d) => Math.max(13, y - d)).find((v) => !taken.some((b) => Math.abs(b.x - x) < b.half + half && Math.abs(b.y - v) < 15));
        if (ty !== undefined) taken.push({ x, y: ty, half });
        const label = ty !== undefined && html`<text class=${w.edit ? 'b' : 's'} x=${x} y=${ty} text-anchor="middle">${name}</text>`;
        if (!w.edit) return html`<g><circle cx=${x} cy=${y} r="4" fill="var(--bg)" stroke="var(--mag)" stroke-width="2" />${label}</g>`;
        const [, leg, n] = /legs\[(\d+)\]\.points\[(\d+)\]/.exec(w.at), here = { kind: 'leg', i: +leg, p: +n };
        return html`<g key=${w.at} class="wp" tabindex="0" role="slider" aria-orientation="vertical" aria-label=${`Height at ${w.name}`} aria-valuemin="0" aria-valuemax="40000" aria-valuenow=${w.alt_ft} aria-valuetext=${`${ft(w.alt_ft)} feet`}
          onPointerDown=${(e) => down(e, { sel: here, drop: (_, dy) => setAlt(w, w.alt_ft - (dy / (BASE - TOP)) * (scale.hi - scale.lo)) })}
          onKeyDown=${(e) => { const d = { ArrowUp: 50, ArrowDown: -50, PageUp: 500, PageDown: -500 }[e.key]; if (d) { e.preventDefault(); setAlt(w, sc.legs[leg].points[n].alt_ft + d); } }}>
          <circle cx=${x} cy=${y} r="20" fill="transparent" /><path d=${`M${x} ${y - 9}l9 9l-9 9l-9-9z`} fill=${sel?.kind === 'leg' && sel.i === +leg && sel.p === +n ? 'var(--mag)' : 'var(--bg)'} stroke="var(--mag)" stroke-width="2.5" />${label}</g>`;
      })}
      ${ed.plane?.planT != null && (() => { // the aircraft now: its place on the plan, at the height it really flies
        const p = ed.plane, x = X(p.planT), y = Y(Math.max(scale.lo, Math.min(scale.hi, p.alt_ft ?? 0))), right = x < W - 170;
        return html`<g class="now" role="img" aria-label=${`The aircraft now, ${ft(Math.round(p.alt_ft ?? 0))} ft`}>
          <line x1=${x} x2=${x} y1=${L.text ? TOP - 20 : 0} y2=${L.shots - 6} stroke="var(--ink)" stroke-width="1.5" stroke-dasharray="4 3" />
          <circle cx=${x} cy=${y} r="15" fill="var(--bg)" stroke="var(--ink)" stroke-width="2" />
          <path d="M-13-2h17l7 2-7 2h-17zM-13-2l-3-7h4l6 7zM-4 1l-4 5h3l6-5z" transform=${`translate(${x + 1} ${y + 1}) scale(.8)`} fill="var(--ink)" />
          ${L.text && html`<text class="b" x=${right ? x + 8 : x - 8} y=${y + 32} text-anchor=${right ? 'start' : 'end'}>${ft(Math.round(p.alt_ft ?? 0))} ft</text>`}</g>`;
      })()}
      ${L.legs !== null && r.legs.map((l) => { const x = X(l.t0), w = Math.max(X(l.t1) - x - 2, 2), name = legName(sc.legs[l.i] ?? l); return html`<g key=${`l${l.i}`} class="leg" onClick=${() => select({ kind: 'leg', i: l.i })}><title>${name}</title>
        <rect x=${x} y=${L.legs} width=${w} height="28" fill=${sel?.kind === 'leg' && sel.i === l.i ? 'var(--low)' : 'var(--bg)'} stroke="var(--line)" />${w > name.length * 7.6 + 10 ? html`<text x=${x + 6} y=${L.legs + 19}>${name}</text>` : w > name.split(',')[0].length * 8 + 8 ? html`<text x=${x + 6} y=${L.legs + 19}>${name.split(',')[0]}</text>` : ''}</g>`; })}
      ${blocks.map(({ i, t, x, w, row, a, b }) => {
        const shot = sc.shots[i], on = i === shotSel, off = r.shots[i].t0 === null, y = L.shots + row * (rowH + GAP);
        // Once filmed, a shot shows what the recording did with it, not what the plan expected.
        const tk = filmed?.[i], done = tk?.k === 'filmed', lost = tk && ['missed', 'short', 'none'].includes(tk.k), next = tk?.k === 'next';
        const fill = on ? 'var(--mag)' : done ? 'var(--goodsoft)' : lost || (!tk && off) ? 'none' : shot.head ? 'var(--mid)' : 'var(--high)';
        const edge = lost || (!tk && off) ? 'var(--bad)' : next ? 'var(--mag)' : done ? 'var(--good)' : 'var(--ink)';
        return html`<g key=${shot.name} class="shot" data-on=${on} tabindex="0" role="button" aria-label=${`Shot ${shot.name}, ${clock(t)}, ${tk ? tk.label.toLowerCase() : off ? 'would be skipped' : 'planned'}`} aria-pressed=${on}
          onPointerDown=${(e) => down(e, { sel: { kind: 'shot', i }, drop: shot.cue && ((dx) => setDelay(i, (shot.delaySec || 0) + (dx / (W - 90)) * total)), end: () => settle(shot.name) })}
          onKeyDown=${(e) => {
            if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select({ kind: 'shot', i }); }
            const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
            if (d && shot.cue) { e.preventDefault(); select({ kind: 'shot', i }); setDelay(i, (shot.delaySec || 0) + d); }
          }}><title>${shot.name}</title>
          <rect x=${a} y=${y - (row ? GAP / 2 : 4)} width=${b - a} height=${rowH + (row ? GAP / 2 : 4) + (row < rows - 1 ? GAP / 2 : 6)} fill="transparent" />
          <rect x=${x} y=${y} width=${w} height=${rowH} fill=${fill} stroke=${edge} stroke-width=${next ? 3 : done ? 2 : 1} stroke-dasharray=${lost || (!tk && off) ? '3 3' : null} /></g>`;
      })}
      ${!L.text ? null : picked ? html`<text class="b" x=${Math.max(16, Math.min(X(picked.t0 ?? picked.want ?? 0), W - 330))} y=${textY}>${sc.shots[shotSel]?.name}, ${sc.shots[shotSel]?.cue ? cueName(sc.shots[shotSel].cue).replace(/^./, (c) => c.toLowerCase()) : 'when the camera is free'}${sc.shots[shotSel]?.delaySec ? ` + ${sc.shots[shotSel].delaySec} s` : ''}</text>`
        : Array.from({ length: Math.floor(total / minutes) + 1 }, (_, k) => html`<text class="s" x=${X(k * minutes)} y=${textY} text-anchor=${k ? 'middle' : 'start'}>${k ? `${(k * minutes) / 60} min` : 'Start'}</text>`)}
    </svg></div>`;
}
