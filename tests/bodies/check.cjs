'use strict';
const fs = require('node:fs'), path = require('node:path');
const {chromium} = require(process.env.PARALLAX_PLAYWRIGHT || 'playwright');
const folder = process.argv[2], cases = JSON.parse(process.argv[3]);
const encoded = fs.readFileSync(path.join(folder, 'boxes.wasm')).toString('base64');

// Run this function unchanged in Node and an offline Chrome page. Each
// resume goes into a separate opaque world in the same Wasm instance.
function play([module, spec]) {
  const wasm = Uint8Array.from(atob(module), c => c.charCodeAt(0));
  const api = new WebAssembly.Instance(new WebAssembly.Module(wasm)).exports;
  api.__wasm_call_ctors?.();
  const size = api.px_boxes_size(), w = api.blood_alloc(size, 16), alt = api.blood_alloc(size, 16);
  const buffer = api.blood_alloc(4096, 16), output = new Uint8Array(4096*(spec.duration+120)+68*spec.wait);
  let used = 0, parallel = false, resting;
  function append(bytes) { output.set(bytes, used); used += bytes.length; }
  function requireOk(ok, msg, tick) {
    if (!ok) throw Error(spec.action+' '+msg+' at tick '+tick);
  }
  function save(world) {
    const len = api.px_boxes_save(world, buffer, 4096);
    requireOk(len > 0 && len <= 4096, 'bad save length', api.px_boxes_stat(world, 1));
    return new Uint8Array(api.memory.buffer, buffer, len).slice();
  }
  function advance(world, tick) {
    if (tick === spec.wait+1) {
      if (spec.action === 'drop') {
        requireOk(api.px_boxes_drop(world) && !api.px_boxes_drop(world), 'support removal', tick);
      } else {
        requireOk(api.px_boxes_push(world, 12, 6, 0, 1) && !api.px_boxes_push(world, 12, 6, 0, 1), 'strike', tick);
      }
    }
    requireOk(api.px_boxes_step(world) && api.px_boxes_stat(world, 1) === tick, 'step', tick);
  }
  try {
    requireOk(api.px_boxes_reset(w), 'reset', 0);
    const start = save(w);
    requireOk(!api.px_boxes_restore(w, buffer, start.length-1), 'accepted truncation', 0);
    new Uint8Array(api.memory.buffer)[buffer+90] ^= 1;
    requireOk(!api.px_boxes_restore(w, buffer, start.length), 'accepted corruption', 0);
    requireOk(save(w).every((v, i) => v === start[i]), 'refusal changed state', 0);
    for (let t = 1; t <= spec.wait+spec.duration; ++t) {
      advance(w, t);
      const state = save(w);
      if (parallel) {
        advance(alt, t);
        const resumed = save(alt);
        requireOk(resumed.length === state.length && resumed.every((v,i) => v === state[i]), 'resume mismatch', t);
      }
      if (spec.restore.includes(t)) {
        new Uint8Array(api.memory.buffer, buffer, state.length).set(state);
        requireOk(api.px_boxes_restore(alt, buffer, state.length), 'restore', t);
        parallel = true;
      }
      if (t === 120) resting = state.slice(64, -4);
      if (t > 120 && t <= spec.wait) {
        requireOk(resting.every((v,i) => state[64+i] === v), 'sleep drift', t);
        append(state.subarray(0, 64));
        append(state.subarray(-4));
      } else append(state);
    }
    let text = '';
    for (let i=0; i<used; i+=8192) text += String.fromCharCode(...output.subarray(i, Math.min(used, i+8192)));
    return btoa(text);
  } finally {
    api.blood_free(buffer, 4096);
    api.blood_free(alt, size);
    api.blood_free(w, size);
  }
}

function compare(result, spec, host) {
  const expected = fs.readFileSync(path.join(folder, spec.action+'.trace')), actual = Buffer.from(result, 'base64');
  if (expected.length !== actual.length) throw Error(host+' '+spec.action+' trace length differs');
  let offset = expected.findIndex((v,i) => actual[i] !== v);
  if (offset >= 0) {
    for (let t=1; t<=spec.wait+spec.duration; ++t) {
      const n = t <= 120 ? 1940 : t <= spec.wait ? 68 : spec.action === 'drop' ? 1784 : 1940;
      if (offset < n) throw Error(host+' '+spec.action+' first mismatch at tick '+t+' byte '+offset);
      offset -= n;
    }
  }
  console.log(host, spec.action, actual.length, 'bytes match native including all resumes');
}

(async () => {
  for (const spec of cases) compare(play([encoded,spec]), spec, 'Node');
  const browser = await chromium.launch({
    executablePath:process.env.PARALLAX_CHROME || '/usr/bin/google-chrome-stable',
    args:['--disable-background-networking','--no-first-run']});
  try {
    const page = await browser.newPage();
    await page.context().setOffline(true);
    for (const spec of cases) compare(await page.evaluate(play, [encoded,spec]), spec, 'Chrome '+browser.version());
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode=1; });
