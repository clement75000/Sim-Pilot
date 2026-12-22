// Form fields. They write to the scenario as you type; empty optional fields leave it.
import { html, useEffect, useRef, useState } from './vendor/preact-htm.mjs';

export function Text({ label, value, set, area, list, placeholder, hint }) {
  const Tag = area ? 'textarea' : 'input';
  return html`<label class="f"><span>${label}</span>
    <${Tag} value=${value ?? ''} list=${list} placeholder=${placeholder} onInput=${(e) => set(e.target.value)} />
    ${hint && html`<span class="small soft">${hint}</span>`}</label>`;
}

/** Keeps what is typed until it is a number in range, then passes it on. Optional when `empty`. */
export function Num({ label, value, set, min = -Infinity, max = Infinity, step = 'any', empty, placeholder }) {
  const [text, setText] = useState(null);
  const shown = text ?? (value ?? '');
  const n = Number(shown);
  const good = String(shown).trim() === '' ? !!empty : Number.isFinite(n) && n >= min && n <= max;
  return html`<label class="f"><span>${label}</span>
    <input type="number" value=${shown} step=${step} min=${min} max=${max} placeholder=${placeholder} aria-invalid=${!good}
      onInput=${(e) => {
        const v = e.target.value;
        setText(v);
        if (v.trim() === '') { if (empty) set(undefined); return; }
        if (Number.isFinite(Number(v)) && Number(v) >= min && Number(v) <= max) set(Number(v));
      }}
      onBlur=${() => setText(null)} />
    ${!good && text !== null && html`<span class="small bad">${Number.isFinite(min) && Number.isFinite(max) ? `From ${min} to ${max}` : 'A number is needed'}</span>`}</label>`;
}

export function Pick({ label, value, options, set }) {
  const known = options.some((o) => (o.options ?? [o]).some((x) => x[0] === (value ?? '')));
  const opt = ([v, name]) => html`<option value=${v} selected=${v === (value ?? '')}>${name}</option>`;
  return html`<label class="f"><span>${label}</span><select value=${value ?? ''} onChange=${(e) => set(e.target.value)}>
    ${!known && html`<option value=${value ?? ''} selected>${value ? `${value} (not found)` : 'Choose'}</option>`}
    ${options.map((o) => (o.options ? html`<optgroup label=${o.label}>${o.options.map(opt)}</optgroup>` : opt(o)))}</select></label>`;
}

export const Tick = ({ label, value, set }) =>
  html`<label class="f ck"><input type="checkbox" checked=${!!value} onChange=${(e) => set(e.target.checked)} />${label}</label>`;

/** Sets a key, or takes it out when there is no value. */
export const put = (o, k, v) => { if (v === undefined || v === '') delete o[k]; else o[k] = v; };

export function useWidth() {
  const ref = useRef();
  const [w, setW] = useState(900);
  useEffect(() => {
    const ro = new ResizeObserver(() => ref.current && setW(ref.current.clientWidth));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}
