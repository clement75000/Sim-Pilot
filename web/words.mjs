// What the files' terms are called on screen.
export const CUES = {
  roll: 'Take-off roll starts', rotate: 'Nose lifts', airborne: 'Wheels leave the ground', 'flaps-up': 'Flaps come up',
  lineup: 'Lined up on the runway', parked: 'Parked', 'orbit-joined': 'On the orbit', final: 'Turned onto final',
  'final-500ft': '500 ft on final', 'final-200ft': '200 ft on final', threshold: 'Over the threshold', flare: 'Flare',
  touchdown: 'Touchdown', stopped: 'Stopped on the runway', 'rolled-out': 'Slowed down after landing', 'go-around': 'If it goes around', 'plan-end': 'End of the flight',
};
const KINDS = { taxi: 'Taxi', takeoff: 'Take-off', route: 'Route', circuit: 'Circuit', hold: 'Straight and level', orbit: 'Orbit', land: 'Landing' };
export const LEGS = KINDS;
export const cueName = (c) => {
  if (CUES[c]) return CUES[c];
  if (c.startsWith('wp-')) return `Reaches ${c.slice(3)}`;
  const m = /^(\w+)-(start|end)$/.exec(c);
  return m && KINDS[m[1]] ? `${KINDS[m[1]]} ${m[2] === 'start' ? 'begins' : 'ends'}` : c;
};
export const legName = (leg) => {
  const k = KINDS[leg.do] ?? leg.do;
  if (leg.do === 'taxi') return leg.to === 'parking' ? 'Taxi to the stand' : `Taxi to runway ${leg.to || '?'}`;
  if (leg.runway !== undefined) return `${k}, ${leg.airport || '?'} ${leg.runway || '?'}`;
  if (leg.do === 'route') return `Route, ${leg.points?.length ?? 0} waypoint${leg.points?.length === 1 ? '' : 's'}`;
  if (leg.do === 'hold') return `Straight and level, ${leg.sec ?? '?'} s`;
  return k;
};
export const BEATS = {
  promise: ['Promise', 'The first 3 seconds: the best image, or the problem'], world: ['World', 'Who, where, when, and what is at stake'],
  effort: ['Effort', 'The flight works towards the goal'], turn: ['Turn', 'Something changes'], payoff: ['Payoff', 'The answer, then a quiet last image'],
};
export const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
export const ft = (x) => Math.round(x).toLocaleString('en');
export const title = (slug) => { const s = String(slug || 'Untitled').replace(/-/g, ' '); return s[0].toUpperCase() + s.slice(1); };
// Which section holds the thing a problem is about.
export const tabOf = (at) =>
  /^legs/.test(at) ? 'flight' : /^shots/.test(at) ? 'shots' : /^sounds/.test(at) ? 'sounds' : /^(start|title|aircraft|place|others)/.test(at) ? 'scene' : 'story';

/** The camera moves for a list, in groups: Shot Director's own first, then the rest as they come. */
const FIRST = ['Only in this flight', 'Made here', 'Shot Director, on the ground', 'Shot Director, in the air', 'Shot Director, anywhere', 'Sequences', 'Large scale'];
export function moveGroups(takes) {
  const groups = {};
  for (const [k, t] of Object.entries(takes)) (groups[t.group] ??= []).push([k, `${t.title}, ${t.sec} s`]);
  const place = (g) => { const n = FIRST.indexOf(g); return n < 0 ? FIRST.length : n; };
  return Object.entries(groups).sort(([a], [b]) => place(a) - place(b)).map(([label, options]) => ({ label, options }));
}

/** When a camera move can be played, from its `when`. */
export function needs({ onGround, minGroundSpeedKt: lo, maxGroundSpeedKt: hi, aircraft }) {
  const speed = lo != null && hi != null ? `from ${lo} to ${hi} kt` : lo != null ? `at ${lo} kt or more` : hi != null ? (hi <= 2 ? 'parked' : `at ${hi} kt or less`) : '';
  const where = onGround === true ? 'on the ground' : onGround === false ? 'in the air' : '';
  const when = [where, speed].filter(Boolean).join(', ');
  return [when && `Only ${when}.`, aircraft && `Only for ${aircraft.join(', ')}.`].filter(Boolean).join(' ');
}
