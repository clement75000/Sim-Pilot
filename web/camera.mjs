// Where the camera of a shot is and what it looks at, moment by moment. Numbers only: take.mjs draws them flat, scene3d.mjs in 3D.
const RAD = Math.PI / 180, clamp = (x, a, b) => Math.max(a, Math.min(b, x));

/** Where a shot's camera goes, [x right, y up, z ahead] in metres; null for one of the aircraft's own views. */
export function trace(shot) {
  if (shot.kind === 'orbit') {
    const n = Math.max(2, Math.ceil(Math.abs(shot.toDeg - shot.fromDeg) / 6));
    return Array.from({ length: n + 1 }, (_, i) => { const a = (shot.fromDeg + ((shot.toDeg - shot.fromDeg) * i) / n) * RAD; return [shot.radius * Math.sin(a), shot.height, shot.radius * Math.cos(a)]; });
  }
  if (shot.kind === 'path') { // Catmull-Rom, as Shot Director's evaluator
    const k = shot.keys, out = [k[0]];
    for (let i = 0; i < k.length - 1; i++) {
      const [a, b, c, d] = [k[i - 1] ?? k[i], k[i], k[i + 1], k[i + 2] ?? k[i + 1]];
      for (let s = 1; s <= 10; s++) { const t = s / 10; out.push([0, 1, 2].map((n) => 0.5 * (2 * b[n] + (c[n] - a[n]) * t + (2 * a[n] - 5 * b[n] + 4 * c[n] - d[n]) * t * t + (3 * b[n] - a[n] - 3 * c[n] + d[n]) * t ** 3))); }
    }
    return out;
  }
  if (shot.kind === 'fixed') { // it stays; from the aircraft it slides back as far as it was ahead, and as far again
    const { ahead, aheadSec = 0, side, up } = shot.anchor, z = ahead ?? aheadSec * 45;
    return [[side, up, z], [side, up, -Math.max(20, z)]];
  }
  return null;
}

// The aircraft the profiles are for: their size is not in them, and both are as wide as this one.
export const CRAFT = { wingspanM: 11, lengthM: 8.3, noseM: 2.4 };
const EASE = { linear: (u) => u, in: (u) => u * u, out: (u) => 1 - (1 - u) ** 2, inOut: (u) => u * u * (3 - 2 * u) };
// Where the pilot's glances go: [heading, pitch] in degrees from straight ahead.
const GLANCE = { panel: [0, -22], left: [-60, -4], right: [60, -4], up: [0, 30], throttle: [12, -40] };

/** How much larger or smaller a take is flown around this aircraft than around the one it was drawn on. */
export const scaleOf = (fit) => (fit?.scaleBy === 'wingspan' ? CRAFT.wingspanM / fit.wingspanM : fit?.scaleBy === 'length' ? CRAFT.lengthM / fit.lengthM : 1);

/** The aircraft at time `t` along `path` [{t, x, y, z}] (metres east, up, south): where it is, and the way it goes as [east, south]. */
export function craftAt(path, t) {
  const at = (s) => {
    const n = path.findIndex((p) => p.t >= s), i = n < 0 ? path.length - 1 : Math.max(1, n), a = path[i - 1] ?? path[i], b = path[i], k = b.t > a.t ? clamp((s - a.t) / (b.t - a.t), 0, 1) : 1;
    return [a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k, a.z + (b.z - a.z) * k];
  };
  const here = at(t);
  for (const d of [6, 20, 60, 240, 1200]) { // still on the ground, it will go where it goes next
    const a = at(t - d), b = at(t + d), n = Math.hypot(b[0] - a[0], b[2] - a[2]);
    if (n > 1) return { at: here, way: [(b[0] - a[0]) / n, (b[2] - a[2]) / n] };
  }
  return { at: here, way: [0, -1] };
}

const place = ({ at, way: [e, s] }, [x, y, z]) => [at[0] - s * x + e * z, at[1] + y, at[2] + e * x + s * z];
const toward = ({ way: [e, s] }, heading, pitch) => { const h = heading * RAD, p = pitch * RAD, f = Math.cos(h) * Math.cos(p), r = Math.sin(h) * Math.cos(p); return [e * f - s * r, Math.sin(p), s * f + e * r]; };

/**
 * The camera `u` (0 to 1) of the way through a shot filmed from t0 to t1: {eye, to, craft, inside}, metres as in `path`.
 * `shot` is the plan's, `take` its camera move, `ground(x, z)` the height there. Null for a camera that is a part of
 * the aircraft, other than the pilot's seat: where it is depends on the aircraft installed.
 */
export function cameraAt({ shot, take, t0, t1, path, ground }, u) {
  // The drawn ground is coarser than the plan's: the aircraft is never shown in it.
  const fly = (s) => { const c = craftAt(path, s); c.at[1] = Math.max(c.at[1], ground(c.at[0], c.at[2]) + 1.5); return c; };
  const t = t0 + (t1 - t0) * u, craft = fly(t);
  const seat = (heading, pitch) => { const eye = place(craft, [-0.3, 0.6, 0.4]), d = toward(craft, heading, pitch); return { eye, to: eye.map((v, i) => v + d[i] * 100), craft, inside: true }; };
  if (shot.head) {
    const now = t - t0, l = (shot.head.looks ?? []).find((x) => now >= x.at && now < x.at + (x.sec ?? 1.2));
    return seat(...(GLANCE[l?.look] ?? [0, 0]));
  }
  if (!take?.shots?.length) return null;
  const all = take.shots.reduce((n, s) => n + s.durationSec, 0);
  let left = u * all, i = 0;
  while (i < take.shots.length - 1 && left >= take.shots[i].durationSec) { left -= take.shots[i].durationSec; i++; }
  const s = take.shots[i], k = scaleOf(take.fit);
  if (s.kind === 'view') return ['captain', 'first-officer'].includes(s.view.role) || s.view.type === 'pilot' ? seat(0, 0) : null;
  const v = (EASE[s.ease] ?? EASE.inOut)(clamp(left / s.durationSec, 0, 1));
  const near = take.fit?.points?.[s.near] ?? [0, 0, 0]; // an engine or a wheel: the keys and the look are about it
  let eye;
  if (s.kind === 'fixed') { // it stands still in the world, placed when this part begins
    const start = t0 + ((u * all - left) / all) * (t1 - t0), from = fly(start), ahead = s.anchor.aheadSec !== undefined ? fly(start + s.anchor.aheadSec) : from;
    eye = place({ at: ahead.at, way: from.way }, [s.anchor.side * k, s.anchor.up * k, (s.anchor.ahead ?? 0) * k]);
    if (s.anchor.aboveGround) eye[1] = ground(eye[0], eye[2]) + s.anchor.up * k;
  } else {
    const line = trace(s), f = v * (line.length - 1), n = Math.min(Math.floor(f), line.length - 2);
    const off = [0, 1, 2].map((c) => (line[n][c] + (line[n + 1][c] - line[n][c]) * (f - n) + near[c]) * k);
    eye = place(craft, off);
    if (s.fromGround) eye[1] = ground(eye[0], eye[2]) + off[1];
  }
  eye[1] = Math.max(eye[1], ground(eye[0], eye[2]) + 1); // never in the ground
  if (s.look?.kind === 'direction') { const d = toward(craft, s.look.heading, s.look.pitch); return { eye, to: eye.map((c, n) => c + d[n] * 100), craft, inside: false }; }
  return { eye, to: place(s.look?.leadSec ? fly(t + s.look.leadSec) : craft, (s.look?.point ?? [0, 0, 0]).map((c, n) => (c + near[n]) * k)), craft, inside: false };
}

/** The camera's path around the aircraft, as `trace` gives it but as large as it is flown: a line for each moving part of the take. */
export function cameraLines({ shot, take }) {
  if (shot.head) return [];
  const k = scaleOf(take.fit);
  return take.shots.map((s) => { const near = take.fit?.points?.[s.near] ?? [0, 0, 0]; return s.kind === 'fixed' ? null : trace(s)?.map((p) => p.map((c, n) => (c + near[n]) * k)); }).filter(Boolean);
}
