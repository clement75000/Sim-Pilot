// A Markdown file of a flight, read in the app: formatted, with a Copy key on the whole file, on every section and on
// every block to paste. Placeholders show what was filled in for them in Publish, and are copied filled in.
import { html, useEffect, useRef, useState } from './vendor/preact-htm.mjs';
import { Md, fillIn } from './md.mjs';
import { CopyButton, Icon } from './shell.mjs';

export const fileUrl = (run, path) => `/files/${encodeURIComponent(run)}/${path.split('/').map(encodeURIComponent).join('/')}`;
const MEDIA = /^(?:videos|miniatures|screenshots)\/\S+\.(?:mp4|mov|webm|png|jpe?g|webp|srt)$/i;

/** [open(path), the reader to put on the page]. `values`: what the placeholders are filled with. */
export function useReader(run, values) {
  const [path, setPath] = useState(null);
  return [setPath, path && html`<${Reader} run=${run} path=${path} values=${values} open=${setPath} close=${() => setPath(null)} />`];
}

function Reader({ run, path, values, open, close }) {
  const [text, setText] = useState(null), [why, setWhy] = useState(''), box = useRef(), back = useRef(document.activeElement);
  useEffect(() => {
    setText(null);
    setWhy('');
    let dead = false;
    fetch(`${fileUrl(run, path)}?v=${Date.now()}`, { credentials: 'same-origin' })
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error('This file can no longer be read. Claude may have moved it.'))))
      .then((t) => { if (!dead) setText(t); }, (e) => { if (!dead) setWhy(e.message); });
    return () => { dead = true; };
  }, [run, path]);
  useEffect(() => {
    box.current?.focus();
    const esc = (e) => { if (e.key === 'Escape') close(); };
    addEventListener('keydown', esc);
    const was = back.current;
    return () => { removeEventListener('keydown', esc); was?.focus?.(); };
  }, []);
  const dir = path.includes('/') ? path.slice(0, path.lastIndexOf('/') + 1) : '';
  // `videos/x.mp4` opens the file; `short-x.md` opens in the reader.
  const file = (c) => {
    if (MEDIA.test(c)) return { href: fileUrl(run, dir + c) };
    if (/^[\w.-]+\.md$/i.test(c)) return { href: fileUrl(run, dir + c), open: (e) => { e.preventDefault(); open(dir + c); } };
    return null;
  };
  const name = path.split('/').at(-1);
  return html`<div class="readerwrap"><button type="button" class="readerscrim" tabindex="-1" aria-hidden="true" onClick=${close}></button>
    <section class="reader panel" role="dialog" aria-modal="true" aria-labelledby="reader-name" tabindex="-1" ref=${box}>
      <header class="readerhead"><${Icon} name="text" /><div><h2 id="reader-name">${name}</h2><p class="small soft">${path}</p></div>
        <div class="row readeracts">${text !== null && html`<${CopyButton} name="Copy the whole file" text=${fillIn(text, values)} />`}
          <a class="button" href=${fileUrl(run, path)} target="_blank" rel="noopener"><${Icon} name="open" />As text</a></div>
        <button type="button" class="iconbtn" aria-label="Close the file" onClick=${close}><${Icon} name="close" /></button></header>
      <div class="readerbody">${why ? html`<p class="bad">${why}</p>` : text === null ? html`<p class="soft">Opening the file</p>` : html`<${Md} text=${text} copy=${{ values, file }} />`}</div>
    </section></div>`;
}
