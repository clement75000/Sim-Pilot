// What a flight hands over to post, as a publisher's desk: one card per piece (the YouTube video, each Short, Reddit,
// the other posts), with its video and thumbnail to download, every text to paste with its length and a Copy key,
// the placeholders filled in once, and a tick for each place it is posted to. A title or a picture chosen for a video goes
// into its own file, publish/<id>.json; the other texts never change.
import { html, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { call } from './editor.mjs';
import { Md, fillIn, HOLE } from './md.mjs';
import { fileUrl, useReader } from './reader.mjs';
import { CopyButton, Head, Icon } from './shell.mjs';

const KIND = { youtube: ['YouTube video', 'video'], short: ['Short', 'video'], highlight: ['Highlight', 'video'], reddit: ['Reddit', 'chat'],
  social: ['Other social posts', 'link'], flightsim: ['flightsim.to page', 'flag'], other: ['Other copy', 'text'] };
const day = (t) => new Date(t * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
/** As YouTube counts the tags field: commas between tags, quotes around a tag of more than one word. */
const tagCount = (t) => { const tags = t.replace(/\n/g, ',').split(',').map((x) => x.trim()).filter(Boolean); return tags.reduce((a, x) => a + x.length + (x.includes(' ') ? 2 : 0), 0) + Math.max(0, tags.length - 1); };
const count = (label, text) => (/^tags$/i.test(label) ? tagCount(text) : [...text].length);
const left = (text, values) => (fillIn(text, values).match(HOLE) ?? []).filter((m) => /[A-Z]{2}/.test(m));

/** Text as it will be pasted, with placeholders marked: filled in, or still to fill. */
function Pasted({ text, values }) {
  const parts = [];
  let last = 0;
  for (const m of text.matchAll(HOLE)) {
    if (!/[A-Z]{2}/.test(m[0])) continue;
    parts.push(text.slice(last, m.index));
    const v = values[m[0]]?.trim();
    parts.push(v ? html`<mark class="hole" data-filled="true" title=${m[0]}>${v}</mark>` : html`<mark class="hole" title="Fill it in at the top of Publish">${m[0]}</mark>`);
    last = m.index + m[0].length;
  }
  parts.push(text.slice(last));
  return html`<div class="pastebox" tabindex="0">${parts}</div>`;
}

function Field({ f, values, choose }) {
  const [pick, setPick] = useState(f.chosen ?? 0), options = f.options ?? [], text = options.length ? options[pick].text : f.text;
  const n = count(f.label, fillIn(text, values)), over = f.limit && n > f.limit, holes = left(text, values);
  return html`<div class="pubfield">
    <div class="pubfieldhead"><h4>${f.label}${options.length > 1 ? html` <span class="small soft">${options.length} to choose from</span>` : ''}</h4>
      <span class="count small" data-over=${!!over}>${n.toLocaleString('en')}${f.limit ? ` / ${f.limit.toLocaleString('en')}` : ''}</span>
      <${CopyButton} class=${holes.length ? '' : 'go'} name=${`Copy ${f.label.toLowerCase()}`} text=${fillIn(text, values)} /></div>
    ${holes.length > 0 && html`<p class="small bad withicon"><${Icon} name="alert" /><span>Still to fill in: ${[...new Set(holes)].join(', ')}</span></p>`}
    ${options.length > 1 ? html`<fieldset class="titles"><legend class="sr">${f.label}</legend>${options.map((o, i) => html`<label key=${i} data-on=${i === pick}>
        <input type="radio" name=${`t-${f.label}-${options[0].text.slice(0, 20)}`} checked=${i === pick} onChange=${() => { setPick(i); choose?.({ title: o.text }); }} />
        <span class="ttext">${o.text}${o.best && html` <span class="badge">Recommended</span>`}</span><span class="count small" data-over=${!!(f.limit && o.text.length > f.limit)}>${[...o.text].length}</span>
        <${CopyButton} text=${fillIn(o.text, values)} label="Copy this title" /></label>`)}</fieldset>`
      : html`<${Pasted} text=${text} values=${values} />`}</div>`;
}

function Pictures({ run, list, choose }) {
  const [on, setOn] = useState(0), main = list[on] ?? list[0];
  if (!main) return null;
  const name = (p) => p.split('/').at(-1), src = (p) => fileUrl(run, `publish/${p}`);
  return html`<div class="pubpics"><figure><a href=${src(main)} target="_blank" rel="noopener"><img src=${src(main)} alt=${name(main)} loading="lazy" /></a>
      <figcaption class="row small"><span>${on === 0 ? html`<b>The pick</b> ` : ''}<span class="soft">${name(main)}</span></span>
        ${choose && on > 0 && html`<button type="button" onClick=${() => choose({ picture: main }).then((ok) => ok && setOn(0))}><${Icon} name="done" />Use this one</button>`}
        <a class=${`button ${choose && on > 0 ? '' : 'push'}`} href=${src(main)} download=${name(main)}><${Icon} name="get" />Download</a></figcaption></figure>
    ${list.length > 1 && html`<div class="pubthumbs" role="group" aria-label="Other pictures">${list.map((p, i) => html`<button type="button" key=${p} aria-pressed=${i === on} title=${name(p)} onClick=${() => setOn(i)}><img src=${src(p)} alt=${name(p)} loading="lazy" /></button>`)}</div>`}</div>`;
}

function Media({ run, p, remote, choose }) {
  const [why, setWhy] = useState(''), path = p.video && `publish/${p.video}`, name = p.video?.split('/').at(-1);
  const reveal = async (what) => { setWhy(''); try { await call('POST', `reveal/${encodeURIComponent(run)}`, { path: what }); } catch (e) { setWhy(e.message); } };
  return html`<div class="pubmedia stack">
    ${path && html`<figure class="pubvideo"><video controls preload="metadata" src=${fileUrl(run, path)} /><figcaption class="small soft">${name}</figcaption></figure>
      <div class="row"><a class="button" href=${fileUrl(run, path)} download=${name}><${Icon} name="get" />Download the video</a>
        ${!remote && html`<button type="button" onClick=${() => reveal(path)}><${Icon} name="folder" />Show in folder</button>`}
        <${CopyButton} text=${path} label="Copy the file's path in the flight's folder" /></div>`}
    ${why && html`<p class="bad small">${why}</p>`}
    <${Pictures} run=${run} list=${p.pictures} choose=${choose} /></div>`;
}

function Places({ p, posted, mark }) {
  return html`<ul class="places">${p.places.map((place) => {
    const key = `${p.id}|${place}`, done = posted[key];
    return html`<li key=${place}><label class="f ck"><input type="checkbox" checked=${!!done} onChange=${(e) => mark(p.id, place, e.target.checked, done?.link)} />
      <span>Posted on <b>${place}</b>${done && html` <span class="small soft">${day(done.at)}</span>`}</span></label>
      ${done && html`<input type="url" class="postlink" aria-label=${`Link to the post on ${place}`} placeholder="Link to the post (optional)" value=${done.link}
        onChange=${(e) => mark(p.id, place, true, e.target.value, done.at)} />`}
      ${done?.link && /^https?:\/\//.test(done.link) && html`<a class="small" href=${done.link} target="_blank" rel="noopener noreferrer"><${Icon} name="open" />Open</a>`}</li>`;
  })}</ul>`;
}

function Piece({ run, p, values, posted, mark, read, remote, choose }) {
  const [lost, setLost] = useState(''), save = p.saves ? async (what) => { setLost(''); try { await choose(p.id, what); return true; } catch (e) { setLost(`Your choice was not kept. ${e.message}`); return false; } } : undefined;
  const places = [...new Set(p.sections.filter((s) => s.fields.length).map((s) => s.platform || s.name))];
  const [tab, setTab] = useState(places[0]), [k, icon] = KIND[p.kind] ?? KIND.other;
  const shown = p.sections.filter((s) => s.fields.length && (s.platform || s.name) === (places.length > 1 ? tab : places[0]));
  const top = p.sections.find((s) => !s.name && s.notes), notes = p.sections.filter((s) => s !== top && s.notes);
  const done = p.places.filter((x) => posted[`${p.id}|${x}`]).length;
  return html`<section class="panel pubpiece" aria-labelledby=${`pp-${p.id}`}>
    <header class="pubhead"><${Icon} name=${icon} /><div><p class="small soft">${k}</p><h3 id=${`pp-${p.id}`}>${p.title}</h3></div>
      <span class=${`small push ${done === p.places.length ? 'good' : 'soft'}`}>${done === p.places.length ? html`<span class="withicon"><${Icon} name="done" />Posted</span>` : `${done} of ${p.places.length} posted`}</span>
      <button type="button" onClick=${() => read(p.file)}><${Icon} name="text" />Read the file</button></header>
    <div class=${`pubgrid ${p.video || p.pictures.length ? '' : 'nomedia'}`}>
      ${(p.video || p.pictures.length > 0) && html`<${Media} run=${run} p=${p} remote=${remote} choose=${save} />`}
      <div class="pubcopy stack">
        ${(lost || p.fault) && html`<p class="bad small withicon" role="alert"><${Icon} name="alert" /><span>${lost || p.fault}</span></p>`}
        ${top && html`<div class="pubbefore"><${Md} text=${top.notes} copy=${{ values }} /></div>`}
        ${places.length > 1 && html`<div class="pubtabs" role="tablist" aria-label="Where to post">${places.map((x) => html`<button type="button" role="tab" key=${x} aria-selected=${x === tab} onClick=${() => setTab(x)}>${x}</button>`)}</div>`}
        ${shown.map((s) => html`<div class="stack" key=${s.name}>${shown.length > 1 && s.name && html`<p class="small soft">${s.name}</p>`}${s.fields.map((f, i) => html`<${Field} key=${`${s.name}-${i}`} f=${f} values=${values} choose=${save} />`)}</div>`)}
        ${!places.length && html`<p class="soft small">Nothing in this file reads as text to paste. Read the file: every section has its own Copy key.</p>`}
        <${Places} p=${p} posted=${posted} mark=${mark} />
      </div></div>
    ${notes.length > 0 && html`<details class="pubnotes"><summary class="withicon"><${Icon} name="info" />Notes from the studio: settings, licences, advice</summary>
      <div class="stack">${notes.map((s) => html`<div key=${s.name}><h4>${s.name}</h4><${Md} text=${s.notes} copy=${{ values }} /></div>`)}</div></details>`}
  </section>`;
}

/** The placeholders, each filled once for every flight. Saved a moment after typing stops. */
function Holes({ list, values, setValues }) {
  const timer = useRef();
  const put = (k, v) => {
    setValues({ ...values, [k]: v });
    clearTimeout(timer.current);
    timer.current = setTimeout(() => call('PUT', 'publish', { values: { [k]: v } }).catch(() => {}), 500);
  };
  return html`<div class="stack"><${Head} as="h3" icon="key">Fill in once<//><p class="small soft">What you type here goes into every text you copy, for this flight and the next ones. The files stay as Claude wrote them.</p>
    <div class="holes">${list.map((h) => html`<label class="f" key=${h.name}><span class="withicon">${values[h.name]?.trim() ? html`<${Icon} name="done" />` : html`<${Icon} name="alert" />`}<code>${h.name}</code></span>
      <input value=${values[h.name] ?? ''} placeholder=${/LINK|URL/.test(h.name) ? 'https://' : ''} onInput=${(e) => put(h.name, e.target.value)} /></label>`)}</div></div>`;
}

/** What is left to post: each place a piece goes to and isn't ticked yet, and the placeholders still empty. */
export const toPost = (kit, posted = kit.posted, values = kit.values) => ({
  places: kit.pieces.reduce((a, p) => a + p.places.filter((x) => !posted[`${p.id}|${x}`]).length, 0),
  holes: kit.placeholders.filter((h) => !values[h.name]?.trim()).length,
});

/** The Publish tab. `ask`: sends a request to Claude, for a kit when there is none. `left`: told what is left to post. */
export function Publish({ run, when, ask, busy, left }) {
  const [kit, setKit] = useState(null), [why, setWhy] = useState(''), [values, setValues] = useState({}), [posted, setPosted] = useState({}), [remote, setRemote] = useState(false);
  const [read, reader] = useReader(run, values);
  useEffect(() => { call('GET', 'lan').then((v) => setRemote(!!v.remote), () => {}); }, []);
  useEffect(() => {
    call('GET', `publish/${encodeURIComponent(run)}`).then((k) => { setKit(k); setValues(k.values); setPosted(k.posted); setWhy(''); }, (e) => setWhy(e.message));
  }, [run, when]);
  useEffect(() => { if (kit) left?.(kit.ready ? toPost(kit, posted, values) : null); }, [kit, posted, values]);
  const mark = async (piece, place, on, link = '', at) => {
    try { setPosted((await call('PUT', `publish/${encodeURIComponent(run)}`, { piece, place, posted: on, link })).posted); } catch (e) { setWhy(e.message); }
  };
  const choose = async (piece, what) => { const k = await call('PUT', `publish/${encodeURIComponent(run)}`, { piece, ...what }); setKit(k); setPosted(k.posted); };
  if (why && !kit) return html`<div class="pubpage"><p class="bad">${why}</p></div>`;
  if (!kit) return html`<div class="pubpage"><p class="soft">Looking for what there is to post</p></div>`;
  if (!kit.ready) {
    return html`<div class="pubpage stack"><${Head} icon="flag">Nothing to post yet<//>
      <p>${kit.loose.length ? 'The cut left finished files, but no publish kit: the folder with each video, its thumbnail and the text to paste.' : 'The Cut step makes the video, the Shorts, the thumbnails and the text to publish. They show up here, ready to post.'}</p>
      ${kit.loose.length > 0 && html`<ul class="small">${kit.loose.map((f) => html`<li key=${f}><a href=${fileUrl(run, f)} target="_blank" rel="noopener"><code>${f}</code></a></li>`)}</ul>
        <div><button class="go" disabled=${busy} onClick=${() => ask('Put the finished videos, thumbnails and copy of this flight into its publish/ folder, as the studio skill lays it out (README.md, videos/, miniatures/, a youtube-<slug>.json and a short-<slug>.json for each video with "sim-pilot" as its source app, social.md with a Reddit post), then run its publish.mjs with --write, and its check.')}>
          <${Icon} name="ai" />Ask Claude for the publish kit</button></div>`}</div>`;
  }
  const places = kit.pieces.flatMap((p) => p.places.map((x) => `${p.id}|${x}`)), done = places.filter((k) => posted[k]).length;
  const holes = kit.placeholders.filter((h) => !values[h.name]?.trim()).length;
  return html`<div class="pubpage stack">
    <section class="panel pubtop stack" aria-labelledby="pub-head">
      <div class="row"><h2 id="pub-head" class="ih"><${Icon} name="flag" /><span>Ready to post: ${kit.pieces.length} piece${kit.pieces.length === 1 ? '' : 's'}</span></h2>
        <span class="small soft push">${done} of ${places.length} places posted${kit.placeholders.length ? `, ${holes} placeholder${holes === 1 ? '' : 's'} to fill in` : ''}</span>
        <button type="button" onClick=${() => read('publish/README.md')}><${Icon} name="text" />Read the index</button></div>
      <p class="small soft">Nothing is uploaded from here: download each file or drag it from its folder, copy each text, and post it yourself. Then tick where it is posted.</p>
      <div class="pubtopgrid">
        ${kit.readme.before.length > 0 && html`<div class="stack"><${Head} as="h3" icon="alert">Before posting<//><ul class="places">${kit.readme.before.map((b) => { const key = `README|${b.slice(0, 100)}`; return html`<li key=${b}><label class="f ck"><input type="checkbox" checked=${!!posted[key]} onChange=${(e) => mark('README', b.slice(0, 100), e.target.checked)} /><span class="md">${b && html`<${Md} text=${b} copy=${{ values }} />`}</span></label></li>`; })}</ul></div>`}
        ${kit.placeholders.length > 0 && html`<${Holes} list=${kit.placeholders} values=${values} setValues=${setValues} />`}
        ${kit.readme.order.length > 0 && html`<div class="stack"><${Head} as="h3" icon="clock">Order<//><ol class="order">${kit.readme.order.map((o) => html`<li key=${o}><${Md} text=${o} copy=${{ values }} /></li>`)}</ol></div>`}
      </div></section>
    ${kit.pieces.map((p) => html`<${Piece} key=${p.id} run=${run} p=${p} values=${values} posted=${posted} mark=${mark} read=${read} remote=${remote} choose=${choose} />`)}
    ${why && html`<p class="bad" role="alert">${why}</p>`}
    ${kit.readme.notes.length > 0 && html`<details class="panel pubnotes"><summary class="withicon"><${Icon} name="info" />${kit.readme.notes.map((n) => n.name).join(', ')}</summary><div class="stack">${kit.readme.notes.map((n) => html`<div key=${n.name}><h4>${n.name}</h4><${Md} text=${n.text} copy=${{ values }} /></div>`)}</div></details>`}
    ${reader}
  </div>`;
}
