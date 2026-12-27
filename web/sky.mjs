// The sun and the light of a flight, from its place, date and time. Numbers only: scene3d.mjs draws them.
const RAD = Math.PI / 180, DAY = 86400000;

/** The moment `date` (YYYY-MM-DD) and local `time` (HH:MM) stand for, in ms, and what to add to it for local time. Without a known `zone`, by the longitude. */
export function moment(date, time, zone, lon) {
  const wall = Date.parse(`${date}T${time}:00Z`);
  if (!Number.isFinite(wall)) return null;
  const guess = Math.round(lon / 15) * 3600000;
  if (!zone) return { ms: wall - guess, add: guess, sure: false };
  try {
    const parts = new Intl.DateTimeFormat('en-GB', { timeZone: zone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
    const add = (ms) => { const p = Object.fromEntries(parts.formatToParts(ms).map((x) => [x.type, x.value])); return Date.parse(`${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}:00Z`) - Math.floor(ms / 60000) * 60000; };
    const first = add(wall - guess), then = add(wall - first); // again, where the clocks change that day
    return { ms: wall - then, add: then, sure: true };
  } catch { return { ms: wall - guess, add: guess, sure: false }; } // a zone this browser doesn't know
}

/** Where the sun is: degrees above the horizon, and its direction from north. Good to about half a degree. */
export function sunAt(ms, lat, lon) {
  const d = ms / DAY - 10957.5, g = (357.529 + 0.98560028 * d) * RAD, L = (280.459 + 0.98564736 * d + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * RAD, e = 23.439 * RAD;
  const ra = Math.atan2(Math.cos(e) * Math.sin(L), Math.cos(L)), dec = Math.asin(Math.sin(e) * Math.sin(L)), h = (280.46061837 + 360.98564736629 * d + lon) * RAD - ra, f = lat * RAD;
  const el = Math.asin(Math.sin(f) * Math.sin(dec) + Math.cos(f) * Math.cos(dec) * Math.cos(h));
  const az = Math.atan2(-Math.sin(h) * Math.cos(dec), Math.sin(dec) * Math.cos(f) - Math.cos(dec) * Math.sin(f) * Math.cos(h));
  return { el: el / RAD, az: (az / RAD + 360) % 360 };
}

const WAYS = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'];
/** For a reader; `to` is the way the shot's camera looks, from north, when there is one. */
export function sunWords({ el, az }, to = null) {
  if (el < -12) return 'Night';
  if (el < -0.8) return 'The sun is below the horizon';
  const off = to === null ? null : ((az - to + 540) % 360) - 180, deg = Math.max(0, Math.round(el));
  const where = off === null ? `in the ${WAYS[Math.round(az / 45) % 8]}` : Math.abs(off) < 45 ? 'in front of the camera' : Math.abs(off) > 135 ? 'behind the camera' : off < 0 ? 'to the left of the camera' : 'to the right of the camera';
  return `Sun ${deg}° high, ${where}`;
}

// By the sun's height: the sky's top and its horizon, and the sunlight.
const SKY = [[-14, [0.04, 0.07, 0.13], [0.09, 0.13, 0.21], [0, 0, 0]], [-5, [0.17, 0.23, 0.37], [0.62, 0.43, 0.42], [0, 0, 0]], [-0.5, [0.3, 0.4, 0.56], [0.95, 0.67, 0.47], [0.5, 0.26, 0.12]],
  [5, [0.36, 0.52, 0.7], [0.95, 0.8, 0.62], [1, 0.76, 0.5]], [16, [0.3, 0.54, 0.82], [0.8, 0.88, 0.94], [1, 0.96, 0.89]]];
/** The light this sun gives, under `cover` (0 to 1) of cloud. `up` is the way to it: x east, y up, z south. */
export function light({ el, az }, cover = 0) {
  const n = SKY.findIndex(([h]) => el < h), i = n < 0 ? SKY.length - 1 : Math.max(1, n), a = SKY[i - 1], b = SKY[i], k = Math.max(0, Math.min(1, (el - a[0]) / (b[0] - a[0])));
  const mix = (c) => a[c].map((v, j) => v + (b[c][j] - v) * k), day = Math.max(0, Math.min(1, (el + 10) / 16)), low = Math.max(Math.sin(el * RAD), 0.25);
  const grey = 1 - 0.65 * cover * cover, dull = (c) => { const m = (c[0] + c[1] + c[2]) / 3 * (1 - 0.15 * cover); return c.map((v) => v + (m - v) * 0.8 * cover ** 3); };
  return { up: [Math.sin(az * RAD) * Math.cos(el * RAD), Math.sin(el * RAD), -Math.cos(az * RAD) * Math.cos(el * RAD)], top: dull(mix(1)), rim: dull(mix(2)), day,
    sun: mix(3).map((v) => (v * 0.36 * grey) / low), shade: [0.6, 0.62, 0.68].map((v) => v * (0.3 + 0.7 * day)), shine: mix(3).map((v) => v * grey) };
}
