// Claude's answers are Markdown. This turns the common parts of it into elements, never into raw HTML:
// headings, paragraphs, bold, italic, code, lists, quotes, tables, rules and links.
// In copy mode (the reader of a file to publish), line breaks stay in text to paste, a ---…--- pair is one block, and every heading,
// quote, block between rules, code block and title in a table gets a Copy key that copies its own source, filled in.
import { html } from './vendor/preact-htm.mjs';
import { CopyButton } from './shell.mjs';

const SAFE = /^(https?:\/\/|mailto:)/i;
const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+?\*\*|__[^_\n]+?__)|(\*[^*\s][^*\n]*?\*)|(\[[^\]\n]+\]\([^)\s]+\))|(https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])|(\[[A-Z0-9][A-Z0-9 .'/&_-]*[A-Z0-9]\](?!\())/g;
/** A placeholder the user fills in once: [FLIGHTSIM.TO LINK]. */
export const HOLE = /\[[A-Z0-9][A-Z0-9 .'/&_-]*[A-Z0-9]\](?!\()/g;
const HAS_HOLE = new RegExp(HOLE.source);
/** The text with every placeholder that has a value replaced by it. */
export const fillIn = (text, values) => String(text ?? '').replace(HOLE, (m) => (/[A-Z]{2}/.test(m) && values?.[m]?.trim() ? values[m] : m));

function hole(name, ctx) {
  const v = ctx?.values?.[name]?.trim();
  return v ? html`<mark class="hole" data-filled="true" title=${name}>${v}</mark>` : html`<mark class="hole" title="To fill in, in Publish">${name}</mark>`;
}

/** Bold, italic, code and links inside one line. `ctx`: the reader's values and how it opens a file. */
export function inline(text, ctx) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const [all, code, bold, em, link, url, ph] = m;
    if (code) {
      const c = code.slice(1, -1), file = ctx?.file?.(c);
      out.push(file ? html`<a class="filelink" href=${file.href} onClick=${file.open} target=${file.open ? undefined : "_blank"} rel="noopener"><code>${inline(c, { ...ctx, file: null })}</code></a>` : ctx && HAS_HOLE.test(c) ? html`<code>${inline(c, { ...ctx, file: null })}</code>` : html`<code>${c}</code>`);
    } else if (bold) out.push(html`<strong>${inline(bold.slice(2, -2), ctx)}</strong>`);
    else if (em) out.push(html`<em>${inline(em.slice(1, -1), ctx)}</em>`);
    else if (link) {
      const [, name, href] = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(link);
      out.push(SAFE.test(href) ? html`<a href=${href} target="_blank" rel="noopener noreferrer">${inline(name, ctx)}</a>` : inline(name, ctx));
    } else if (url) out.push(html`<a href=${url} target="_blank" rel="noopener noreferrer">${url}</a>`);
    else if (ph && ctx && /[A-Z]{2}/.test(ph)) out.push(hole(ph, ctx));
    else out.push(all);
    last = m.index + all.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
const FENCE = /^\s*```/;
const HEAD = /^(#{1,6})\s+(.*?)\s*#*$/;
const ROW = (line) => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
const TABLE = (line, next) => line.includes('|') && /^\s*\|?\s*:?-{3,}/.test(next ?? '');
const starts = (line, next) => FENCE.test(line) || HEAD.test(line) || ITEM.test(line) || /^\s*>/.test(line) || RULE.test(line) || TABLE(line, next);
const dedent = (lines) => { const n = Math.min(...lines.filter((l) => l.trim()).map((l) => /^\s*/.exec(l)[0].length)); return lines.map((l) => l.slice(Number.isFinite(n) ? n : 0)); };
const plain = (cell) => cell.replace(/\*\*|__|`/g, '').replace(/←.*$/, '').trim();

/** A Copy key over a block: it copies `text`, filled in. */
const Copy = ({ text, ctx, label }) => html`<${CopyButton} class="blockcopy" text=${ctx ? fillIn(text, ctx.values) : text} label=${label} />`;

/** Items, with deeper ones inside the item above them. */
function list(items, from, depth, ctx) {
  const ordered = /\d/.test(items[from].mark), out = [];
  let i = from;
  while (i < items.length && items[i].indent >= depth) {
    const it = items[i], kids = [];
    i++;
    if (i < items.length && items[i].indent > it.indent) { const [sub, next] = list(items, i, items[i].indent, ctx); kids.push(sub); i = next; }
    out.push(html`<li>${inline(it.text, ctx)}${kids}</li>`);
  }
  return [ordered ? html`<ol start=${parseInt(items[from].mark, 10) || 1}>${out}</ol>` : html`<ul>${out}</ul>`, i];
}

/** What a heading at `i` holds: its own line down to the next heading of the same level or higher. */
function sectionEnd(lines, i, level) {
  let fence = false;
  for (let j = i + 1; j < lines.length; j++) {
    if (FENCE.test(lines[j])) fence = !fence;
    const h = !fence && HEAD.exec(lines[j]);
    if (h && h[1].length <= level) return j;
  }
  return lines.length;
}

function blocks(lines, ctx) {
  const out = [];
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    if (FENCE.test(line)) {
      const body = [];
      for (i++; i < lines.length && !FENCE.test(lines[i]); i++) body.push(lines[i]);
      i++;
      const text = dedent(body).join('\n');
      out.push(html`<div class="codeblock"><pre><code>${ctx ? inline(text, { ...ctx, file: null }) : text}</code></pre><${CopyButton} text=${ctx ? fillIn(text, ctx.values) : text} label="Copy the code" /></div>`);
      continue;
    }
    const h = HEAD.exec(line);
    if (h) {
      const level = h[1].length, Tag = level <= 2 ? 'h3' : 'h4';
      if (ctx && level > 1) {
        const end = sectionEnd(lines, i, level);
        out.push(html`<div class="mdhead"><${Tag}>${inline(h[2], ctx)}</${Tag}><${CopyButton} class="sectioncopy" name="Copy this section" text=${fillIn(lines.slice(i, end).join('\n').trim(), ctx.values)} /></div>`);
      } else out.push(html`<${Tag}>${inline(h[2], ctx)}</${Tag}>`);
      i++;
      continue;
    }
    if (RULE.test(line)) {
      const end = ctx ? lines.findIndex((l, j) => j > i && RULE.test(l)) : -1;
      if (end > 0) { // text between two rules: one block to paste, such as a description
        const body = lines.slice(i + 1, end), text = body.join('\n').replace(/^\n+|\n+$/g, '');
        out.push(html`<div class="paste"><div class="pastehead"><span class="small soft">Text to paste, ${text.length.toLocaleString('en')} characters</span><${CopyButton} name="Copy" text=${fillIn(text, ctx.values)} /></div><div class="md">${blocks(body, { ...ctx, breaks: true })}</div></div>`);
        i = end + 1;
        continue;
      }
      out.push(html`<hr />`);
      i++;
      continue;
    }
    if (TABLE(line, lines[i + 1])) {
      const head = ROW(line), rows = [], col = ctx ? head.findIndex((c) => /^titles?$/i.test(plain(c))) : -1;
      for (i += 2; i < lines.length && lines[i].includes('|') && lines[i].trim(); i++) rows.push(ROW(lines[i]));
      out.push(html`<div class="scroll"><table><thead><tr>${head.map((c) => html`<th>${inline(c, ctx)}</th>`)}</tr></thead><tbody>${rows.map((r) => html`<tr>${r.map((c, n) => html`<td>${n === col && plain(c) ? html`<span class="cellcopy"><span>${inline(c, ctx)}</span><${Copy} text=${plain(c)} ctx=${ctx} label="Copy this title" /></span>` : inline(c, ctx)}</td>`)}</tr>`)}</tbody></table></div>`);
      continue;
    }
    if (/^\s*>/.test(line)) {
      const body = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) body.push(lines[i].replace(/^\s*>\s?/, ''));
      out.push(ctx ? html`<div class="quote"><blockquote>${blocks(body, { ...ctx, breaks: true })}</blockquote><${Copy} text=${body.join('\n')} ctx=${ctx} label="Copy this text" /></div>` : html`<blockquote>${blocks(body, ctx)}</blockquote>`);
      continue;
    }
    if (ITEM.test(line)) {
      const items = [];
      for (; i < lines.length; i++) {
        const m = ITEM.exec(lines[i]);
        if (m) items.push({ indent: m[1].length, mark: m[2], text: m[3] });
        else if (/^\s+(>|```)/.test(lines[i])) break; // a quote or code under an item: a block of its own
        else if (lines[i].trim() && /^\s+/.test(lines[i]) && items.length) items.at(-1).text += ` ${lines[i].trim()}`;
        else if (!lines[i].trim() && ITEM.test(lines[i + 1] ?? '')) continue;
        else break;
      }
      const base = Math.min(...items.map((x) => x.indent));
      let at = 0;
      while (at < items.length) { const [node, next] = list(items, at, base, ctx); out.push(node); at = next; }
      continue;
    }
    const para = [];
    for (; i < lines.length && lines[i].trim() && !(para.length && starts(lines[i], lines[i + 1])); i++) para.push(lines[i].trim());
    // Text to paste keeps its line breaks; prose wrapped by hand in the file reads as one paragraph.
    out.push(ctx?.breaks ? html`<p>${para.flatMap((p, n) => (n ? [html`<br />`, ...inline(p, ctx)] : inline(p, ctx)))}</p>` : html`<p>${inline(para.join(' '), ctx)}</p>`);
  }
  return out;
}

const split = (text) => String(text ?? '').replace(/\r/g, '').split('\n');

/** A block of Markdown, as Claude wrote it. With `copy` ({values, file}), as a file to publish from. */
export const Md = ({ text, class: cls, copy }) => html`<div class=${`md ${copy ? 'copymode' : ''} ${cls ?? ''}`}>${blocks(split(text), copy)}</div>`;
