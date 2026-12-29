// Run after building routescli.main. The matching graph benchmark is independent
// of rendering, star generation, AI, IO and process startup.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const binary = fileURLToPath(new URL('../bin/routes', import.meta.url));
const root = process.env.PARALLAX_REFERENCE_ROOT;
if (!root) throw new Error('Set PARALLAX_REFERENCE_ROOT to the optional reference checkout with src/sim.js');
const source = readFileSync(join(root, 'src', 'sim.js'), 'utf8')
  .replaceAll('\r\n', '\n');
// The simulation is a browser script with no exports. Pin the source before
// loading it, so edits to the original project cannot silently move the target.
assert.equal(createHash('sha256').update(source).digest('hex'),
  'b2d0e242a30d21f42130317856dd8acf4284a1d60dd601a800fd07e2ac619777',
  'Pocket Universe sim.js changed. Review the baseline before changing its digest.');
const start = source.indexOf('// nearest neighbours', source.indexOf('function galStart()'));
const end = source.indexOf('G.nextRival=', start);
assert.ok(start >= 0 && end > start);
const { genSystems, hs, rng } = Function(source + '\nreturn { genSystems, hs, rng }')();
// Only the original nearest-neighbor block of galStart is in the timed path.
// Both builders allocate their output and temporary grid on each call.
const original = Function('xyz', 'const G={xs:xyz, M:xyz.length/3, R:100};\n' +
  source.slice(start, end) + '\nreturn G.nn;');

// Algorithm control. Also apply the new grid and bounded insertion to JS,
// separating the effect of dropping the full sorts from changing the runtime.
function packed(xyz) {
  const n = xyz.length / 3;
  const offsets = new Uint32Array(52 * 52 + 1);
  const keys = new Uint32Array(n);
  for (let i = 0; i < n; i++) {
    const x = xyz[i * 3], z = xyz[i * 3 + 2];
    if (!(Math.abs(x) <= 120 && Math.abs(z) <= 120 && Number.isFinite(xyz[i * 3 + 1])))
      throw Error('invalid coordinate');
    keys[i] = (Math.floor(x / 6) + 26) * 52 + Math.floor(z / 6) + 26;
    offsets[keys[i]]++;
  }
  for (let i = 1; i < offsets.length; i++) offsets[i] += offsets[i - 1];
  const points = new Float64Array(n * 3);
  const ids = new Uint32Array(n);
  for (let i = n - 1; i >= 0; i--) {
    const pos = --offsets[keys[i]];
    ids[pos] = i;
    for (let j = 0; j < 3; j++) points[pos * 3 + j] = xyz[i * 3 + j];
  }
  const links = new Uint32Array(n * 7), best = new Float64Array(7);
  for (let p = 0; p < n; p++) {
    const id = ids[p], cell = keys[id], out = id * 7;
    const x = points[3*p], y = points[3*p+1], z = points[3*p+2];
    let r = 1;
    search: for (; r < 5; r++) {
      let count = 0;
      for (let row = 0; row <= r*2; row++) {
        const lo = cell - r*53 + row*52;
        count += offsets[lo + 2*r + 1] - offsets[lo];
        if (count >= 8) break search;
      }
    }
    best.fill(Infinity);
    links.fill(id, out, out + 7);
    for (let row = 0; row <= r*2; row++) {
      const lo = cell - r*53 + row*52;
      for (let j = offsets[lo]; j < offsets[lo + 2*r + 1]; j++) {
        if (ids[j] === id) continue;
        const dx = points[j*3] - x, dy = points[j*3+1] - y, dz = points[j*3+2] - z;
        const d = dx*dx + dy*dy + dz*dz;
        if (d >= best[6]) continue;
        let k = 6;
        while (k > 0 && d < best[k-1]) {
          best[k] = best[k-1];
          links[out+k] = links[out+k-1];
          k--;
        }
        best[k] = d;
        links[out+k] = ids[j];
      }
    }
  }
  return links;
}

function run(args, input) {
  const result = spawnSync(binary, args, { input });
  if (result.error) throw result.error;
  assert.equal(result.status, 0, result.stderr.toString() || 'routes process failed');
  return result.stdout;
}

function native(xyz, warmups, runs) {
  const input = Buffer.alloc(xyz.length * 4);
  xyz.forEach((v, i) => input.writeFloatLE(v, i * 4));
  const bytes = run([String(warmups), String(runs)], input);
  const count = xyz.length / 3 * 7;
  assert.equal(bytes.length, runs * 8 + count * 4);
  return {
    times: Array.from({ length: runs }, (_, i) => Number(bytes.readBigUInt64LE(i * 8)) / 1e6),
    edges: Uint32Array.from({ length: count }, (_, i) => bytes.readUInt32LE(runs * 8 + i * 4))
  };
}

function measure(build, xyz, warmups, runs) {
  const times = [];
  let edges;
  for (let i = 0; i < warmups + runs; i++) {
    const before = performance.now();
    edges = build(xyz);
    const elapsed = performance.now() - before;
    assert.ok(edges[i % edges.length] >= 0);
    if (i >= warmups) times.push(elapsed);
  }
  return { times, edges };
}

function verify(expected, actual, label) {
  assert.equal(actual.length, expected.length);
  expected.forEach((id, i) => assert.equal(actual[i], id, label + ' route ' + i));
}

function galaxy(seed, g, count) {
  // Galaxy parameters in Pocket Universe src/main.js galP.
  const r = rng(hs(seed, 'g', g));
  const gp = { arms: 2 + Math.floor(r() * 3), wind: 1.4 + r() * 1.6, R: 100 };
  return genSystems(hs(seed, 's', g), gp, count).xs;
}

const xyz = galaxy('TIDAL', 10036, 2400);
const coords = run([]);
assert.equal(coords.length, xyz.byteLength);
xyz.forEach((v, i) => assert.equal(coords.readFloatLE(i * 4), v, 'TIDAL coordinate ' + i));

// Exercise duplicate positions, ties across cells, radius expansion and
// isolated systems. Include an independent spiral with another random seed.
for (const example of [
  new Float32Array([0,0,0, 1,0,0, -1,0,0, 0,0,1, 0,0,-1, 0,1,0, 0,-1,0,
    0,0,0, 12,0,0, 23,0,0, 120,0,-120, -120,0,120]),
  galaxy('EMBER', 17, 800)
]) {
  const expected = original(example);
  verify(expected, native(example, 0, 1).edges, 'Blood fixture');
  verify(expected, packed(example), 'Packed JS fixture');
}

const warmups = 12, runs = 31;
const baseline = measure(original, xyz, warmups, runs);
const control = measure(packed, xyz, warmups, runs);
const blood = native(xyz, warmups, runs);
verify(baseline.edges, blood.edges, 'Blood');
verify(baseline.edges, control.edges, 'Packed JS');

function report(label, { times }) {
  const sorted = times.toSorted((a, b) => a - b);
  const median = sorted[Math.floor(sorted.length / 2)];
  const p95 = sorted[Math.ceil(sorted.length * 0.95) - 1];
  console.log(label.padEnd(22), 'median', median.toFixed(3), 'ms | p95', p95.toFixed(3), 'ms');
  return median;
}

console.log('Pocket Universe TIDAL / 10036 | 2,400 systems | all 7,200 coordinates and 16,800 routes match');
console.log('Graph construction only | Node', process.version, '|', warmups, 'warmups +', runs, 'timed builds per mode');
const sourceMs = report('Original JS sort', baseline);
const controlMs = report('Packed JS top seven', control);
const bloodMs = report('Blood top seven', blood);
console.log('Median time ratios | original / Blood', (sourceMs / bloodMs).toFixed(2) + 'x',
  '| packed JS / Blood', (controlMs / bloodMs).toFixed(2) + 'x');
