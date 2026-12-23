// The launcher's window: install Sim Pilot (from the release zip), or start it, check what it needs, update and remove it.
import { html, render, useEffect, useState } from './app/vendor/preact-htm.mjs';

async function call(name, body) {
  const r = await fetch(`/api/${name}`, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
  return data;
}

const CHANNEL = { stable: 'Stable', development: 'Development' };
const CHANNEL_WORDS = { stable: 'Releases, tested.', development: 'Every change merged into master, before it is released. It may break.' };
const DAY = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

/** "0.1.0", or a development build by its commit on master: "master 62a4d9d". */
const named = (v) => { const m = /^dev-([0-9a-f]{7})$/.exec(v || ''); return m ? `master ${m[1]}` : v; };

/** What a development build is: the change that made it, and when. Nothing for a release. */
function Commit({ about }) {
  if (!about || !(about.title || about.date)) return null;
  return html`<p class="small soft">${about.title}${about.title && about.date ? ' · ' : ''}${about.date ? DAY.format(new Date(about.date)) : ''}</p>`;
}

function useLauncher() {
  const [view, setView] = useState(null);
  const [error, setError] = useState(null);
  const [lost, setLost] = useState(false);
  useEffect(() => {
    let stop = false, timer;
    const tick = async () => {
      try { const v = await call('state'); if (!stop) { setView(v); setLost(false); } }
      catch { if (!stop) setLost(true); }
      if (!stop) timer = setTimeout(tick, document.hidden ? 5000 : 1500);
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, []);
  const act = async (name, body = {}) => {
    setError(null);
    try { const v = await call(name, body); if (v && v.mode) setView(v); return v; }
    catch (e) { setError(e.message); }
  };
  return { view, error, setError, lost, act };
}

function Job({ job, onClose }) {
  if (!job) return null;
  const title = { install: 'Installing Sim Pilot', update: 'Updating Sim Pilot', back: 'Going back', uninstall: 'Removing Sim Pilot', skill: 'Installing the sim-pilot skill' }[job.what] || 'Working';
  return html`<section class="panel job" data-state=${job.state} aria-live="polite">
    <div class="row"><h2>${title}${job.state === 'running' ? '…' : job.state === 'done' ? ': done' : ': it did not work'}</h2>
      ${job.state !== 'running' && onClose && html`<button class="quiet push" onClick=${onClose}>Close</button>`}</div>
    <ol>${job.lines.map((l) => html`<li>${l}</li>`)}</ol>
    ${job.error && html`<p class="bad">${job.error}</p>`}
  </section>`;
}

function Check({ c, busy, act }) {
  const mark = c.ok ? '\u2713' : c.need ? '!' : '\u2013';
  const fixing = busy.includes(c.id);
  return html`<li class="check" data-ok=${c.ok} data-need=${c.need}>
    <span class="mark" aria-hidden="true">${mark}</span>
    <b>${c.name}${!c.need && !c.ok ? html` <span class="soft small">optional</span>` : ''}</b>
    <span class="detail" data-path=${c.ok && /^[A-Za-z]:\\/.test(c.detail)} title=${c.detail}>${fixing ? 'Installing in its own window. Come back here when it has finished.' : c.detail}</span>
    ${c.fix && c.fix !== 'repo' && html`<button disabled=${fixing} onClick=${() => act('fix', { id: c.id })}>${fixing ? 'Installing' : c.fix_label}</button>`}
    ${c.fix === 'repo' && html`<button onClick=${() => act('repo', { pick: true })}>${c.fix_label}</button>`}
  </li>`;
}

function Checks({ view, act }) {
  const need = view.checks.filter((c) => c.need), more = view.checks.filter((c) => !c.need);
  const repo = view.checks.find((c) => c.id === 'repo');
  return html`<section class="panel card">
    <div class="row"><h2>Ready to fly</h2><button class="quiet push" onClick=${() => act('checks')}>Check again</button></div>
    <ul class="checks">${need.map((c) => html`<${Check} key=${c.id} c=${c} busy=${view.fixing} act=${act} />`)}</ul>
    ${!repo.ok && html`<p class="small soft">No folder yet? <button class="quiet" onClick=${() => act('repo', { default: true })}>Use Documents\\Sim Pilot flights</button></p>`}
    <p class="sub">For filming and the cut</p>
    <ul class="checks">${more.map((c) => html`<${Check} key=${c.id} c=${c} busy=${view.fixing} act=${act} />`)}</ul>
  </section>`;
}

function AppCard({ view, act }) {
  const { app, ready, prefs } = view;
  const missing = view.checks.filter((c) => c.need && !c.ok).map((c) => c.name.toLowerCase());
  return html`<section class="panel card lead">
    <div class="state"><span class="dot" data-on=${app.running} data-bad=${!app.running && !!app.error}></span>
      <h2>${app.running ? (app.url ? 'Sim Pilot is running' : 'Sim Pilot is starting') : 'Sim Pilot is stopped'}</h2></div>
    ${app.running && app.url && html`<p class="url">${app.url.replace(/\?key=.*/, '')}</p>`}
    ${!app.running && app.error && html`<p class="bad small">${app.error}</p>`}
    <div class="row">
      ${app.running
        ? html`<button class="go" disabled=${!app.url} onClick=${() => act('open')}>Open Sim Pilot</button><button onClick=${() => act('stop')}>Stop</button>`
        : html`<button class="go" disabled=${!ready} onClick=${() => act('start')}>Start Sim Pilot</button>`}
    </div>
    ${!app.running && !ready && html`<p class="small soft">Needs ${missing.join(', ')} first: see below.</p>`}
    ${app.running && html`<p class="small soft">Stopping it ends the app only. A step Claude is doing, and a flight being flown, carry on: the app shows them again when it starts.</p>`}
    <label class="f ck small"><input type="checkbox" checked=${prefs.autostart} onChange=${(e) => act('prefs', { autostart: e.currentTarget.checked })} />Start Sim Pilot when this window opens</label>
    ${app.lines.length > 0 && html`<details><summary>What the app printed</summary><pre class="log">${app.lines.join('\n')}</pre></details>`}
  </section>`;
}

function Updates({ view, act }) {
  const inst = view.installed, [channel, setChannel] = useState(inst.channel);
  const offer = view.offer && view.offer.channel === channel ? view.offer : null;
  const fresh = offer && offer.version !== inst.current;
  // A build installed before the launcher kept its title: the offer says what it is, when it is the same.
  const now = inst.about.current.title ? inst.about.current : offer && offer.version === inst.current ? offer : inst.about.current;
  const pick = (c) => { setChannel(c); act('check-update', { channel: c }); };
  return html`<section class="panel card">
    <h2>Updates</h2>
    <div class="seg" role="group" aria-label="Channel">${Object.entries(CHANNEL).map(([k, v]) => html`<button aria-pressed=${channel === k} onClick=${() => pick(k)}>${v}</button>`)}</div>
    <p class="small soft">${CHANNEL_WORDS[channel]}</p>
    <div><p>Installed: <b>${named(inst.current)}</b></p><${Commit} about=${now} /></div>
    ${view.offer_error && html`<p class="small bad">${view.offer_error}</p>`}
    ${offer && (fresh
      ? (offer.channel === 'development'
        ? html`<div><p><b>${named(offer.version)}</b> is newer:</p><${Commit} about=${offer} /></div>`
        : html`<p><b>${offer.version}</b> is available${offer.notes ? ':' : '.'}</p>${offer.notes && html`<p class="notes">${offer.notes}</p>`}`)
      : html`<p class="small soft">This is the latest ${CHANNEL[channel].toLowerCase()} version.</p>`)}
    <div class="row">
      ${fresh && html`<button class="go" onClick=${() => act('update', { channel })}>Update to ${named(offer.version)}</button>`}
      <button onClick=${() => act('check-update', { channel })}>Check now</button>
      ${inst.previous && html`<button class="quiet" onClick=${() => act('back')}>Go back to ${named(inst.previous)}</button>`}
    </div>
  </section>`;
}

function Places({ view, act }) {
  return html`<section class="panel card">
    <h2>Folders</h2>
    <div class="row">
      <button disabled=${!view.checks.find((c) => c.id === 'repo').ok} onClick=${() => act('folder', { which: 'repo' })}>Flights</button>
      <button onClick=${() => act('folder', { which: 'data' })}>Settings and logs</button>
      <button onClick=${() => act('folder', { which: 'install' })}>Sim Pilot itself</button>
    </div>
    <label class="f ck small"><input type="checkbox" checked=${view.prefs.desktop} onChange=${(e) => act('prefs', { desktop: e.currentTarget.checked })} />Shortcut on the desktop</label>
  </section>`;
}

const SEEN = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

function useNow(every) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), every); return () => clearInterval(t); }, [every]);
  return now;
}

/** Other devices: the same switch, address, pairing code and device list as the app's Settings, Other devices. */
/** A QR code as the launcher sends it: unit squares in one path, the quiet zone included. */
function Qr({ code, label }) {
  return html`<svg class="qr" viewBox=${`0 0 ${code.size} ${code.size}`} role="img" aria-label=${label} shape-rendering="crispEdges">
    <rect width=${code.size} height=${code.size} fill="#fff" /><path d=${code.path} fill="#000" /></svg>`;
}

function Devices({ view, act }) {
  const lan = view.lan || { devices: [] }, now = useNow(1000);
  const [picked, setPicked] = useState(null);
  const address = lan.addresses && (lan.addresses.includes(picked) ? picked : lan.addresses[0]);
  const code = lan.code && lan.code.until * 1000 > now ? lan.code : null;
  const left = code ? Math.max(0, Math.round((code.until * 1000 - now) / 1000)) : 0;
  const ask = (body, sure) => (!sure || confirm(sure)) && act('lan', body);
  return html`<section class="panel card" id="devices">
    <h2>Other devices</h2>
    <label class="f ck small"><input type="checkbox" checked=${!!lan.on} disabled=${lan.on === null || lan.on === undefined}
      onChange=${(e) => ask({ on: e.currentTarget.checked })} />Let a tablet or phone on this network use Sim Pilot</label>
    ${lan.error && html`<p class="small bad">${lan.error}</p>`}
    ${lan.on && !lan.app && html`<p class="small soft">Start Sim Pilot to pair a device: the address and the code work while it runs.</p>`}
    ${lan.on && lan.app && lan.running && html`
      ${lan.addresses.length ? html`<div class="scan">
          ${lan.qr && lan.qr[address] && html`<${Qr} code=${lan.qr[address]} label=${`QR code of ${address}`} />`}
          <p class="small soft">On the device, scan this code with the camera, or open the address${lan.addresses.length > 1 ? ' of the network it is on' : ''}.</p>
        </div>
        ${lan.addresses.length === 1
          ? html`<p class="url big">${address}</p>`
          : html`<div class="addrs" role="radiogroup" aria-label="Address">${lan.addresses.map((a) => html`<button role="radio" aria-checked=${a === address} onClick=${() => setPicked(a)}>${a}</button>`)}</div>`}` : html`<p class="small bad">No network found.</p>`}
      ${code
        ? html`<div class="pair"><p class="small soft">and type the code</p><p class="digits" aria-label=${`Pairing code ${code.digits.split('').join(' ')}`}>${code.digits.slice(0, 3)} ${code.digits.slice(3)}</p>
            <p class="small soft">For one device, for ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')} more, 5 tries.</p></div>
            <div><button onClick=${() => ask({ code: true })}>New code</button></div>`
        : html`<div><button class="go" onClick=${() => ask({ code: true })}>Show a pairing code</button></div>`}`}
    ${lan.devices.length > 0 && html`<p class="sub">Paired</p><ul class="checks">${lan.devices.map((d) => html`<li class="check device" key=${d.id}>
        <span class="mark" aria-hidden="true">\u2022</span><b>${d.name}</b>
        <span class="detail">${[d.ip, d.seen && `seen ${SEEN.format(new Date(d.seen * 1000))}`].filter(Boolean).join(' · ')}</span>
        <button onClick=${() => ask({ remove: d.id }, `Remove ${d.name}? It will need a new code to use Sim Pilot again.`)}>Remove</button></li>`)}</ul>
      ${lan.devices.length > 1 && html`<div><button class="quiet" onClick=${() => ask({ remove: 'all' }, 'Remove every paired device?')}>Remove all</button></div>`}`}
    <p class="small soft">A paired device can do all you can here, Claude's steps included: pair only your own. The connection is not encrypted, so use a network you trust.
      The first time, Windows may ask whether Python may use the network: allow private networks.</p>
  </section>`;
}

function Remove({ view, act, open }) {
  const [asking, setAsking] = useState(open), [data, setData] = useState(false);
  return html`<section class="panel card" id="uninstall">
    <h2>Remove Sim Pilot</h2>
    ${!asking
      ? html`<div><button class="danger" onClick=${() => setAsking(true)}>Uninstall…</button></div>`
      : html`<p class="small">This removes Sim Pilot, its shortcuts and its entry in Settings, Apps. Your flights stay in their folder.</p>
        <label class="f ck small"><input type="checkbox" checked=${data} onChange=${(e) => setData(e.currentTarget.checked)} />Also delete the settings, paired devices and caches (${view.data})</label>
        <div class="row"><button class="danger go" onClick=${() => act('uninstall', { data })}>Uninstall</button><button class="quiet" onClick=${() => setAsking(false)}>Keep it</button></div>`}
  </section>`;
}

function Installed({ view, act }) {
  const [hideJob, setHideJob] = useState(null);
  const job = view.job && hideJob !== view.job ? view.job : null;
  return html`<div class="lw">
    <header class="lhead"><h1><img src="app/icon.svg" alt="" width="30" height="30" />Sim Pilot <span class="ver">${named(view.installed.current)} · ${CHANNEL[view.installed.channel] || ''}</span></h1>
      <button class="quiet push" onClick=${() => act('quit')} title="Stops Sim Pilot and closes this window">Quit</button></header>
    ${job && html`<${Job} job=${job} onClose=${() => setHideJob(view.job)} />`}
    <div class="lgrid">
      <div class="stack"><${AppCard} view=${view} act=${act} /><${Checks} view=${view} act=${act} /></div>
      <div class="stack"><${Devices} view=${view} act=${act} /><${Updates} view=${view} act=${act} /><${Places} view=${view} act=${act} /><${Remove} view=${view} act=${act} open=${location.hash === '#uninstall'} /></div>
    </div>
  </div>`;
}

function Setup({ view, act }) {
  const [desktop, setDesktop] = useState(true), [autostart, setAutostart] = useState(true);
  const job = view.job && view.job.what === 'install' ? view.job : null;
  const done = job && job.state === 'done';
  return html`<main class="panel setup">
    <p class="brand"><img src="app/icon.svg" alt="" width="28" height="28" />Sim Pilot ${view.version}</p>
    <h1>${done ? 'Sim Pilot is installed' : 'Install Sim Pilot'}</h1>
    ${!done && html`<p>Plan a flight for Microsoft Flight Simulator, have Claude fly and film it, then cut and publish it.</p>
      <p class="small soft">Sim Pilot goes to <b>${view.root}</b>, for you only: no administrator rights needed. It brings its own Python. Your flights stay in a folder you choose.</p>
      ${view.installed && html`<p class="small">Sim Pilot ${named(view.installed.current)} is installed already. Installing ${view.version} replaces it and keeps your settings and flights.
        <button class="quiet" onClick=${() => act('open-installed')}>Open the installed one</button></p>`}
      <label class="f ck"><input type="checkbox" checked=${desktop} onChange=${(e) => setDesktop(e.currentTarget.checked)} />Shortcut on the desktop (one is always added to the Start menu)</label>
      <label class="f ck"><input type="checkbox" checked=${autostart} onChange=${(e) => setAutostart(e.currentTarget.checked)} />Start Sim Pilot when the launcher opens</label>`}
    ${!view.can_install && html`<p class="bad">This copy can't install: run Sim Pilot.cmd from the unzipped release folder.</p>`}
    <${Job} job=${job} />
    <div class="row">
      ${done
        ? html`<button class="go" onClick=${() => act('open-installed')}>Open Sim Pilot</button>`
        : html`<button class="go" disabled=${!view.can_install || (job && job.state === 'running')} onClick=${() => act('install', { desktop, autostart })}>${view.installed ? `Install ${view.version}` : 'Install'}</button>`}
    </div>
    ${done && html`<p class="small soft">You can delete the downloaded zip and its folder now. Sim Pilot is in the Start menu.</p>`}
  </main>`;
}

function Launcher() {
  const { view, error, setError, lost, act } = useLauncher();
  useEffect(() => { if (view && view.closing) setTimeout(() => window.close(), 300); }, [view && view.closing]);
  if (!view) return html`<p class="loading">${lost ? 'The launcher is not answering.' : 'Opening the Sim Pilot launcher'}</p>`;
  if (view.closing || lost) {
    const words = view.job && view.job.what === 'uninstall' ? 'Sim Pilot is removed. You can close this window.' : 'You can close this window.';
    return html`<main class="panel bye"><p class="brand"><img src="app/icon.svg" alt="" width="28" height="28" />Sim Pilot</p><p>${words}</p></main>`;
  }
  const page = view.mode === 'installed' && view.installed ? html`<${Installed} view=${view} act=${act} />` : html`<${Setup} view=${view} act=${act} />`;
  return html`${error && html`<div class="lw alert"><p class="panel card bad" role="alert">${error} <button class="quiet" onClick=${() => setError(null)}>OK</button></p></div>`}${page}`;
}

render(html`<${Launcher} />`, document.getElementById('app'));
