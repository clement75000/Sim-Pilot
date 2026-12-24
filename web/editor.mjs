// The scenario being edited: undo, saving, and the server's view of it.

/** Whether Sim Pilot answers: every request tells, so the top bar can show it. */
export const link = { up: true, at: 0, listeners: new Set() };
const heard = (up) => {
  link.at = Date.now();
  if (up === link.up) return;
  link.up = up;
  for (const f of link.listeners) f(up);
};

/** `wait`: ms before giving up, for a request that must answer fast. Others wait as long as they need. */
export async function call(method, path, body, { wait } = {}) {
  let r;
  try {
    r = await fetch(`/api/${path}`, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body && JSON.stringify(body), signal: wait ? AbortSignal.timeout(wait) : undefined });
    heard(true);
  } catch {
    heard(false);
    throw Object.assign(new Error('Sim Pilot is not answering. Is it still running?'), { status: 0 });
  }
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && data.pair) location.replace('/'); // this device was removed: back to pairing
  if (!r.ok) throw Object.assign(new Error(data.error || `Error ${r.status}`), { status: r.status, ...data, message: data.error });
  return data;
}

export class Editor {
  constructor(run, { scenario, version, library }, changed) {
    Object.assign(this, { run, scenario, version, library, changed });
    this.scenario.legs ??= [];
    this.scenario.shots ??= [];
    this.past = [];
    this.future = [];
    this.result = null;
    this.saved = 'saved'; // saved | waiting | saving | failed | conflict
    this.verdict = null; // the skill's own check, until the next edit
    this.revision = this.savedRevision = 0;
    this.dead = false;
    this.poll = setInterval(() => this.lookOutside(), 3000);
    this.plane = null; // where a pilot flying this run is now, with the track it flew and its time on the plan
    this.trail = [];
    this.film = null; // since filming began: {name, now, shots: name → {reason, t0, t1, steady, in}, recordings, list, done}; name, list and done are the newest recording's
    this.watchPlane();
    this.assess();
  }

  /** Every second while a pilot flies this run, every 3 s otherwise; with what was recorded since filming began. */
  async watchPlane() {
    let p = null, film = this.film;
    if (!document.hidden) {
      try {
        const r = await call('GET', `live/${encodeURIComponent(this.run)}`);
        p = r.flying && Number.isFinite(r.lat) ? r : null;
        film = r.film ?? null;
      } catch { /* asked again soon */ }
    }
    if (this.dead) return;
    const was = this.plane, filmChanged = JSON.stringify(film) !== JSON.stringify(this.film);
    this.film = film;
    if (p) {
      const last = this.trail.at(-1);
      if (!last || last[0] !== p.lat || last[1] !== p.lon) this.trail = [...this.trail.slice(-1499), [p.lat, p.lon]];
      p.planT = this.onPlan(p, was?.planT);
    } else if (!document.hidden) this.trail = [];
    this.plane = p;
    if (p || was || filmChanged) this.changed();
    this.planeTimer = setTimeout(() => this.watchPlane(), p ? 1000 : 3000);
  }

  /**
   * The aircraft's time on the plan. The shots start on the pilot's cues, so it is placed from the latest one:
   * after the place that cue has on the plan and before the next cue it has yet to send, at the nearest point
   * of that stretch, and never back. Without a cue the plan knows, the nearest point of the whole plan.
   */
  onPlan(p, after) {
    const s = this.result?.samples;
    if (!s?.length) return null;
    const k = Math.cos((p.lat * Math.PI) / 180), far = (q) => (q.lat - p.lat) ** 2 + ((q.lon - p.lon) * k) ** 2;
    const near = (list) => list.reduce((a, b) => (far(b) < far(a) ? b : a));
    const span = cueSpan(this.result, p.cue);
    if (span) {
      const from = after != null && after >= span.t0 && after <= span.t1 ? after : span.t0;
      // A flight runs about as fast as its plan: not much further than the time since the cue.
      const to = Math.min(span.t1, p.cue.ago == null ? Infinity : span.t0 + p.cue.ago * 1.5 + 30);
      const pool = s.filter((q) => q.t >= from && q.t <= to);
      return pool.length ? near(pool).t : from;
    }
    const ahead = after == null ? [] : s.filter((q) => q.t >= after - 20 && q.t <= after + 300);
    // With nothing to go on, the earliest place about as near in a leg of the kind the pilot flies now:
    // a flight back to where it left starts at the start, and its approach is the landing, not the climb-out.
    const spans = (this.result.legs ?? []).filter((l) => l.do === p.phase);
    const mine = s.filter((q) => spans.some((l) => q.t >= l.t0 && q.t <= l.t1)), pool = mine.length ? mine : s;
    const d = Math.sqrt(far(near(pool))) + 0.01, best = pool.find((q) => Math.sqrt(far(q)) <= d);
    const next = ahead.length ? near(ahead) : best;
    return (far(next) < far(best) * 4 + 1e-6 ? next : best).t; // jumps only when far off the expected part
  }

  /** One change. Edits with the same key within a second are one step to undo. */
  edit(change, key = null) {
    const next = structuredClone(this.scenario);
    change(next);
    if (JSON.stringify(next) === JSON.stringify(this.scenario)) return;
    const now = Date.now();
    if (!(key && key === this.lastKey && now - this.lastAt < 1000)) this.past.push(this.scenario);
    if (this.past.length > 300) this.past.shift();
    this.lastKey = key;
    this.lastAt = now;
    this.future = [];
    this.show(next);
  }

  undo() { this.step(this.past, this.future); }
  redo() { this.step(this.future, this.past); }
  step(from, to) {
    if (!from.length) return;
    to.push(this.scenario);
    this.lastKey = null;
    this.show(from.pop());
  }

  show(scenario) {
    this.scenario = scenario;
    this.revision++;
    this.verdict = null;
    if (this.saved !== 'conflict') {
      this.saved = 'waiting';
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.save(), 600);
    }
    this.assess();
    this.changed();
  }

  /** The newest scenario is assessed; while one request runs, only the last change waits. */
  async assess() {
    if (this.asking) return void (this.again = true);
    this.asking = true;
    do {
      this.again = false;
      try {
        const r = await call('POST', `plan/${encodeURIComponent(this.run)}`, { scenario: this.scenario });
        if (this.dead) return;
        this.result = r;
        this.offline = null;
        clearTimeout(this.later);
        // Ground heights arrive in the background.
        if (r.pending) this.later = setTimeout(() => this.assess(), r.heights.fetching ? 400 : 15000);
      } catch (e) {
        this.offline = e.message;
        clearTimeout(this.later);
        this.later = setTimeout(() => this.assess(), 4000);
      }
      if (!this.dead) this.changed();
    } while (this.again && !this.dead);
    this.asking = false;
  }

  async save() {
    clearTimeout(this.timer);
    if (this.saving) {
      await this.saving;
      return this.save();
    }
    if (this.revision === this.savedRevision || this.saved === 'conflict') return;
    const revision = this.revision;
    this.saved = 'saving';
    this.changed();
    this.saving = call('PUT', `runs/${encodeURIComponent(this.run)}`, { scenario: this.scenario, base: this.version })
      .then((r) => {
        this.version = r.version;
        this.savedRevision = revision;
        this.saved = this.revision === revision ? 'saved' : 'waiting';
      })
      .catch((e) => {
        this.saved = e.status === 409 ? 'conflict' : 'failed';
        this.why = e.message;
        if (e.status === 409) this.theirs = e.version;
        else this.timer = setTimeout(() => this.save(), 4000);
      });
    await this.saving;
    this.saving = null;
    this.changed();
  }

  /** Claude Code may edit the same file: show its change at once, or ask when both changed. */
  async lookOutside() {
    if (this.saved !== 'saved' || document.hidden) return;
    try {
      const seen = this.version;
      const { version, moves } = await call('GET', `version/${encodeURIComponent(this.run)}`);
      if (moves !== this.library.moves && !this.dead) await this.newMoves();
      if (version === seen || seen !== this.version || this.saved !== 'saved' || this.dead) return;
      await this.takeTheirs();
    } catch { /* the next look says it */ }
  }

  /** The camera moves changed (a new one in Shot Director, a file saved there, one made here): list them again. */
  async newMoves() {
    const library = await call('GET', `library/${encodeURIComponent(this.run)}`);
    this.moves(library);
  }

  moves(library) {
    if (this.dead) return;
    this.library = library;
    this.assess();
    this.changed();
  }

  async takeTheirs() {
    const revision = this.revision;
    const r = await call('GET', `runs/${encodeURIComponent(this.run)}`);
    if (this.dead || revision !== this.revision) return;
    this.past.push(this.scenario); // still one undo away
    this.future = [];
    this.lastKey = null;
    this.version = r.version;
    this.library = r.library;
    this.scenario = r.scenario;
    this.scenario.legs ??= [];
    this.scenario.shots ??= [];
    this.revision++;
    this.savedRevision = this.revision;
    this.saved = 'saved';
    this.verdict = null;
    this.outside = Date.now();
    this.assess();
    this.changed();
  }

  keepMine() {
    this.version = this.theirs;
    this.saved = 'waiting';
    return this.save();
  }

  async check() {
    await this.save();
    if (this.saved !== 'saved') return;
    const revision = this.revision;
    this.checking = true;
    this.changed();
    try {
      const v = await call('POST', `check/${encodeURIComponent(this.run)}`, {});
      if (revision === this.revision) this.verdict = v;
    } catch (e) {
      this.verdict = { ok: false, problems: [e.message], notes: [] };
    }
    this.checking = false;
    this.changed();
  }

  close() {
    this.dead = true;
    clearInterval(this.poll);
    clearTimeout(this.planeTimer);
    clearTimeout(this.later);
    clearTimeout(this.timer);
    if (this.revision !== this.savedRevision && this.saved !== 'conflict')
      fetch(`/api/runs/${encodeURIComponent(this.run)}`, {
        method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scenario: this.scenario, base: this.version }),
      }).catch(() => {});
  }
}

// Changes that touch more than one place ------------------------------------------------------------
export const freeName = (names, base) => {
  let n = 1;
  while (names.includes(n === 1 ? base : `${base}-${n}`)) n++;
  return n === 1 ? base : `${base}-${n}`;
};

// What was recorded of each shot since filming began: [class, mark, label, words in a count].
export const TAKEN = {
  filmed: ['filmed', '\u2713', 'Recorded', 'recorded'], next: ['next', '\u25cf', 'Next, or recording now', 'next'],
  come: ['come', '', 'Still to record', 'still to record'], short: ['fix', '!', 'Cut short', 'cut short'],
  missed: ['skip', '\u00d7', 'Skipped', 'skipped'], none: ['come', '', 'Not recorded', 'not recorded'],
};
const ENDED = { skipped: 'Skipped: its moment had passed while the camera was busy, never came, or the aircraft was not as the camera move needs.',
  refused: 'Shot Director refused the camera move.', stopped: 'Stopped before its end.', viewPicked: 'Cut short: someone picked a view in the simulator.',
  replaced: 'Cut short: another camera move replaced it.', notShown: 'Shot Director never showed it.',
  outOfRing: 'Cut short: the aircraft flew out of the camera\'s reach.', error: 'It failed with an error.' };

/** Each shot as the recordings since filming began left it. The recorder plays its shot list one at a time, in order. */
export function filmStatus(film, shots) {
  if (!film) return null;
  const list = film.list.length ? film.list : film.recordings === 1 ? shots.map((x) => x.name) : [];
  const last = list.reduce((a, name, n) => (film.done.includes(name) ? n : a), -1);
  const [next, ...come] = film.now ? list.slice(last + 1) : [];
  return shots.map((x) => {
    const got = film.shots[x.name];
    let k = 'none';
    if (x.name === next) k = 'next';
    else if (got?.reason === 'finished') k = 'filmed';
    else if (come.includes(x.name)) k = 'come';
    else if (got) k = got.reason === 'skipped' ? 'missed' : 'short';
    const [cls, mark, label] = TAKEN[k];
    return { k, cls, mark, label, got, why: got && ['missed', 'short'].includes(k) ? ENDED[got.reason] ?? `It ended: ${got.reason}.` : null };
  });
}

/**
 * Where the pilot's latest cue ({cue, n}: the n-th of that name) lies on the plan: from its time there to
 * the next cue the plan sends. Null when the plan never sends it (a go-around, say).
 */
export function cueSpan(result, cue) {
  if (!cue?.cue) return null;
  const all = [...(result?.cues ?? [])].sort((a, b) => a.t - b.t), same = all.filter((c) => c.cue === cue.cue);
  if (!same.length) return null;
  const t0 = same[Math.min(cue.n ?? 0, same.length - 1)].t;
  return { t0, t1: all.find((c) => c.t > t0)?.t ?? Math.max(result.seconds ?? t0, t0) };
}

/** The director films in list order: puts shot i where its moment comes. Returns its new index. */
export function reorder(sc, i, cues) {
  const first = {};
  for (const c of cues ?? []) first[c.cue] ??= c.t;
  const want = (s) => (s.cue && first[s.cue] !== undefined ? first[s.cue] + (s.delaySec || 0) : null);
  const mine = want(sc.shots[i]);
  if (mine === null) return i;
  const [shot] = sc.shots.splice(i, 1);
  let to = 0;
  sc.shots.forEach((s, n) => { const w = want(s); if (w !== null && w <= mine) to = n + 1; });
  sc.shots.splice(to, 0, shot);
  return to;
}

const soundUses = (sc) => (sc.sounds ?? []).flatMap((s) => (Array.isArray(s?.use) ? s.use.filter((u) => u) : []));

export function renameShot(sc, i, name) {
  const old = sc.shots[i].name;
  sc.shots[i].name = name;
  if (!old || sc.shots.some((s) => s.name === old)) return;
  for (const part of [...(sc.story?.beats ?? []), ...(sc.shorts ?? [])])
    if (Array.isArray(part?.shots)) part.shots = part.shots.map((n) => (n === old ? name : n));
  for (const u of soundUses(sc)) if (u.shot === old) u.shot = name;
}

export function removeShot(sc, i) {
  const [{ name }] = sc.shots.splice(i, 1);
  if (sc.shots.some((s) => s.name === name)) return;
  for (const part of [...(sc.story?.beats ?? []), ...(sc.shorts ?? [])])
    if (Array.isArray(part?.shots)) part.shots = part.shots.filter((n) => n !== name);
  for (const s of sc.sounds ?? []) if (Array.isArray(s?.use)) s.use = s.use.filter((u) => u?.shot !== name);
}

export function setBeat(sc, name, beat, beats) {
  sc.story ??= {};
  sc.story.beats ??= [];
  for (const b of sc.story.beats) b.shots = (b.shots ?? []).filter((n) => n !== name);
  if (!beat) return;
  let b = sc.story.beats.find((x) => x.beat === beat);
  if (!b) {
    b = { beat, viewer: '', shots: [] };
    sc.story.beats.push(b);
    sc.story.beats.sort((x, y) => beats.indexOf(x.beat) - beats.indexOf(y.beat));
  }
  b.shots.push(name);
}

export function renameWaypoint(sc, leg, n, name) {
  const p = sc.legs[leg].points[n];
  const old = `wp-${p.name ?? n}`;
  p.name = name;
  const gone = !sc.legs.some((l) => l.do === 'route' && l.points.some((q, i) => `wp-${q.name ?? i}` === old));
  if (gone) for (const s of sc.shots) if (s.cue === old) s.cue = `wp-${name}`;
}
