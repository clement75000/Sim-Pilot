// Claude's answers are Markdown. This turns the common parts of it into elements, never into raw HTML:
// headings, paragraphs, bold, italic, code, lists, quotes, tables, rules and links.
import { html } from './vendor/preact-htm.mjs';
import { CopyButton } from './shell.mjs';

const SAFE = /^(https?:\/\/|mailto:)/i;
const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+?\*\*|__[^_\n]+?__)|(\*[^*\s][^*\n]*?\*)|(\[[^\]\n]+\]\([^)\s]+\))|(https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])/g;

/** Bold, italic, code and links inside one line. */
export function inline(text) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const [all, code, bold, em, link, url] = m;
    if (code) out.push(html`<code>${code.slice(1, -1)}</code>`);
    else if (bold) out.push(html`<strong>${inline(bold.slice(2, -2))}</strong>`);
    else if (em) out.push(html`<em>${inline(em.slice(1, -1))}</em>`);
    else if (link) {
      const [, name, href] = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(link);
      out.push(SAFE.test(href) ? html`<a href=${href} target="_blank" rel="noopener noreferrer">${inline(name)}</a>` : inline(name));
    } else if (url) out.push(html`<a href=${url} target="_blank" rel="noopener noreferrer">${url}</a>`);
    else out.push(all);
    last = m.index + all.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
const ROW = (line) => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
const starts = (line, next) => /^\s*```/.test(line) || /^#{1,6}\s/.test(line) || ITEM.test(line) || /^\s*>/.test(line) || RULE.test(line) || (line.includes('|') && /^\s*\|?\s*:?-{3,}/.test(next ?? ''));

/** Items, with deeper ones inside the item above them. */
function list(items, from, depth) {
  const ordered = /\d/.test(items[from].mark), out = [];
  let i = from;
  while (i < items.length && items[i].indent >= depth) {
    const it = items[i], kids = [];
    i++;
    if (i < items.length && items[i].indent > it.indent) { const [sub, next] = list(items, i, items[i].indent); kids.push(sub); i = next; }
    out.push(html`<li>${inline(it.text)}${kids}</li>`);
  }
  return [ordered ? html`<ol start=${parseInt(items[from].mark, 10) || 1}>${out}</ol>` : html`<ul>${out}</ul>`, i];
}

function blocks(text) {
  const lines = String(text ?? '').replace(/\r/g, '').split('\n'), out = [];
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    if (/^\s*```/.test(line)) {
      const body = [];
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) body.push(lines[i]);
      i++;
      out.push(html`<div class="codeblock"><pre><code>${body.join('\n')}</code></pre><${CopyButton} text=${body.join('\n')} label="Copy the code" /></div>`);
      continue;
    }
    const h = /^(#{1,6})\s+(.*?)\s*#*$/.exec(line);
    if (h) { out.push(h[1].length <= 2 ? html`<h3>${inline(h[2])}</h3>` : html`<h4>${inline(h[2])}</h4>`); i++; continue; }
    if (RULE.test(line)) { out.push(html`<hr />`); i++; continue; }
    if (line.includes('|') && /^\s*\|?\s*:?-{3,}/.test(lines[i + 1] ?? '')) {
      const head = ROW(line), rows = [];
      for (i += 2; i < lines.length && lines[i].includes('|') && lines[i].trim(); i++) rows.push(ROW(lines[i]));
      out.push(html`<div class="scroll"><table><thead><tr>${head.map((c) => html`<th>${inline(c)}</th>`)}</tr></thead><tbody>${rows.map((r) => html`<tr>${r.map((c) => html`<td>${inline(c)}</td>`)}</tr>`)}</tbody></table></div>`);
      continue;
    }
    if (/^\s*>/.test(line)) {
      const body = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) body.push(lines[i].replace(/^\s*>\s?/, ''));
      out.push(html`<blockquote>${blocks(body.join('\n'))}</blockquote>`);
      continue;
    }
    if (ITEM.test(line)) {
      const items = [];
      for (; i < lines.length; i++) {
        const m = ITEM.exec(lines[i]);
        if (m) items.push({ indent: m[1].length, mark: m[2], text: m[3] });
        else if (lines[i].trim() && /^\s+/.test(lines[i]) && items.length) items.at(-1).text += ` ${lines[i].trim()}`;
        else if (!lines[i].trim() && ITEM.test(lines[i + 1] ?? '')) continue;
        else break;
      }
      const base = Math.min(...items.map((x) => x.indent));
      let at = 0;
      while (at < items.length) { const [node, next] = list(items, at, base); out.push(node); at = next; }
      continue;
    }
    const para = [];
    for (; i < lines.length && lines[i].trim() && !(para.length && starts(lines[i], lines[i + 1])); i++) para.push(lines[i].trim());
    out.push(html`<p>${inline(para.join(' '))}</p>`);
  }
  return out;
}

/** A block of Markdown, as Claude wrote it. */
export const Md = ({ text, class: cls }) => html`<div class=${`md ${cls ?? ''}`}>${blocks(text)}</div>`;
