// Asks a Shot Director checkout, through its own code (packages/take-format), what the app can't know by itself.
//   node takes_job.mjs <checkout>            its built-in takes, as a pack
//   node takes_job.mjs <checkout> check      reads takes (a JSON list) on stdin: for each, what is wrong with it, or null
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const [repo, what] = process.argv.slice(2);
const format = await import(pathToFileURL(join(repo, 'packages/take-format/src/index.ts')).href);
let out;
if (what === 'check') {
  let text = '';
  for await (const part of process.stdin.setEncoding('utf8')) text += part;
  out = JSON.parse(text).map((t) => { const r = format.parseDocumentValue(t); return r.ok ? null : r.error; });
} else {
  out = { format: format.PACK_FORMAT, version: format.FORMAT_VERSION, title: 'Shot Director', author: 'Shot Director', license: 'CC0-1.0',
    takes: format.BUILT_IN_TAKES ?? format.PRESETS };
}
process.stdout.write(JSON.stringify(out));
