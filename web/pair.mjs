// The pairing page a new device gets on the local network. The right code sets this device's key; then the app opens.
const form = document.getElementById('pair'), field = document.getElementById('code'), why = document.getElementById('why'), go = document.getElementById('go'), label = document.getElementById('golabel');

field.addEventListener('input', () => { field.value = field.value.replace(/\D/g, '').slice(0, 6); why.hidden = true; });
form.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (field.value.length !== 6) { why.textContent = 'The code has 6 digits.'; why.hidden = false; return; }
  go.disabled = true;
  label.textContent = 'Pairing';
  try {
    const r = await fetch('/api/pair', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code: field.value }) });
    const data = await r.json().catch(() => ({}));
    if (r.ok) { location.replace('/'); return; }
    why.textContent = data.error || `Error ${r.status}`;
  } catch {
    why.textContent = 'Sim Pilot is not answering. Is it still running, and is this device on the same network?';
  }
  why.hidden = false;
  field.value = '';
  field.focus();
  go.disabled = false;
  label.textContent = 'Pair';
});
