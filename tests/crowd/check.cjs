// Compare each native checkpoint with the independent Wasm instance. Use
// the public getters to check the geometry without querying navigation.
'use strict';
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const [folder, seed, mode, ticks, resumes, roster = '64'] = process.argv.slice(2);
const count = seed === 'stress' ? +(mode || '64') : +roster;
assert([64, 144, 192].includes(count));
const mod = new WebAssembly.Module(fs.readFileSync(path.join(folder, 'crossing.wasm')));
assert.deepEqual(WebAssembly.Module.imports(mod), []);
const api = new WebAssembly.Instance(mod).exports;
api.__wasm_call_ctors?.();
const s = api.blood_alloc(api.px_size(), 16);
const size = 68 + 32 * count, capacity = api.px_limit(), buffer = api.blood_alloc(capacity, 16);
const stat = k => api.px_stat(s, k), agent = (i, k) => api.px_agent(s, i, k);
const indices = n => Array.from({length:n}, (_, i) => i);
const agents = indices(count);
assert.equal(capacity, 6212);
const resets = new Map([[64, api.px_reset], [144, api.px_reset_busy], [192, api.px_reset_full]]);
const reset = resets.get(count);
const others = [...resets].filter(([n]) => n !== count).map(([, f]) => f);
const opened = (kind, t) => +(kind === 'open' || kind === 'toggle' && (t < 696 || t > 3000));

function stress() {
    const summary = {};
    for (const kind of ['open', 'closed', 'toggle']) {
        let least = Infinity, longest = 0, mostSlowed = 0;
        const late = [];
        for (let trial = 0; trial < 80; trial++) {
            assert.equal(reset(s, trial), 1);
            let delay = 0;
            for (let t = 1; t <= 6000; t++) {
                assert.equal(api.px_step(s, opened(kind, t)), 1);
                assert.equal(stat(11), 0);
                if (t > 60) mostSlowed = Math.max(mostSlowed, stat(4));
                delay += stat(10);
                if (kind === 'toggle' && t === 3000) assert.equal(stat(2), 0);
            }
            least = Math.min(least, stat(3));
            longest = Math.max(longest, delay);
            // Preserve the original 50-second test for regular traffic.
            // For the denser crossing record anyone missing it and follow
            // the original schedule to distinguish long trips from deadlock.
            const waiting = agents.filter(i => !agent(i, 8));
            if (count === 64) assert.deepEqual(waiting, [], kind + ' seed ' + trial);
            if (waiting.length) {
                const pending = new Set(waiting);
                for (let t = 6001; t <= 12000 && pending.size; t++) {
                    assert.equal(api.px_step(s, opened(kind, t)), 1);
                    assert.equal(stat(11), 0);
                    for (const i of pending) if (agent(i, 8)) {
                        late.push({seed:trial, id:i+1, firstArrival:t});
                        pending.delete(i);
                    }
                }
                assert.equal(pending.size, 0, kind + ' seed ' + trial + ' stalled IDs ' +
                    [...pending].map(i => i + 1).join(', '));
            }
        }
        summary[kind] = {seeds:80, ticks:6000, fewestArrivals:least, longestDrain:longest, mostSlowed,
                         allArrivedBy6000:late.length === 0, late};
    }
    return summary;
}

function replay() {
    const raw = fs.readFileSync(path.join(folder, 'native.bin'));
    const marks = JSON.parse(resumes);
    const bytes = () => Buffer.from(api.memory.buffer, buffer, size);
    assert.equal(raw.length, size * (+ticks + 1));
    assert.equal(reset(s, +seed), 1);
    assert.equal(stat(1), count);
    const walls = indices(stat(9)).map(i => indices(4).map(k => api.px_wall(s, i, k)));
    const end = count === 192 ? 4 : 6.5;
    assert.equal(walls[1][1], -end);
    assert.equal(walls[2][3], end);
    const xs = new Float64Array(count), zs = new Float64Array(count);
    let centre = 0, bypass = 0, drain = 0, min2 = Infinity, max2 = 0, nearPeak = 0;
    let mostSlowed = 0, steering = 0, contacts = 0, firstArrival = 0, firstClosed = 0;
    for (let t = 0; t <= +ticks; t++) {
        if (t) assert.equal(api.px_step(s, opened(mode, t)), 1);
        assert.equal(api.px_save(s, buffer, capacity), size);
        const expected = raw.subarray(t * size, (t + 1) * size);
        if (!bytes().equals(expected)) {
            const off = bytes().findIndex((b, i) => b !== expected[i]);
            throw Error('First mismatch at tick ' + t + ', byte ' + off + ' of snapshot, seed ' + seed + ', ' + mode);
        }
        if (marks.includes(t)) {
            const other = others[marks.indexOf(t) % 2];
            assert.equal(other(s, 123), 1);
            bytes().set(expected);
            assert.equal(api.px_load(s, buffer, size), 1);
            assert.equal(stat(1), count);
            assert.equal(api.px_load(s, buffer, size - 1), 0);
            bytes()[80] ^= 8;
            assert.equal(api.px_load(s, buffer, size), 0);
            assert.equal(api.px_save(s, buffer, size), size);
            assert(bytes().equals(expected));
        }
        assert.equal(stat(0), t);
        assert.equal(stat(11), 0);
        const open = stat(2);
        if (!open && !firstClosed) firstClosed = t;
        if (opened(mode, t) && t) assert.equal(open, 1);
        drain += stat(10);
        steering += stat(12);
        contacts += stat(6);
        if (t > 60) mostSlowed = Math.max(mostSlowed, stat(4));
        nearPeak = Math.max(nearPeak, stat(5));
        if (!firstArrival && stat(3)) firstArrival = t;
        let arrivals = 0;
        for (const i of agents) {
            const x = agent(i, 1), z = agent(i, 2), vx = agent(i, 3), vz = agent(i, 4);
            if (!t && count === 192) {
                const base = 9.2 + .72 * (Math.floor(i / 8) % 12);
                assert(Math.abs(x) >= base - .00001 && Math.abs(x) <= base + .12001);
                assert.equal(x > 0, i >= 96);
                assert(Math.abs(z - (2 * (i % 8) - 7)) <= .20001);
            }
            assert.equal(agent(i, 0), i + 1);
            assert.equal(agent(i, 5), +(i >= count / 2));
            arrivals += agent(i, 8);
            assert(Math.abs(x) <= 17.72001 && Math.abs(z) <= 9.72001);
            assert(vx*vx + vz*vz <= 2.881**2);
            if (t) {
                max2 = Math.max(max2, (x - xs[i])**2 + (z - zs[i])**2);
                if ((x >= 0) !== (xs[i] >= 0)) {
                    if (Math.abs(z) < 2.5) {
                        assert(open);
                        centre++;
                    } else {
                        assert(Math.abs(z) >= end + .27999);
                        bypass++;
                    }
                }
            }
            for (let j = open; j < walls.length; j++) {
                const w = walls[j];
                assert(x <= w[0] - .27999 || x >= w[2] + .27999 || z <= w[1] - .27999 || z >= w[3] + .27999);
            }
            for (let j = 0; j < i; j++) min2 = Math.min(min2, (x - xs[j])**2 + (z - zs[j])**2);
            xs[i] = x;
            zs[i] = z;
        }
        assert.equal(arrivals, stat(3));
        assert.equal(centre, stat(7));
        assert.equal(bypass, stat(8));
    }
    assert(min2 >= .55999**2);
    assert(max2 <= (2.89/120)**2, 'maximum displacement ' + Math.sqrt(max2));
    assert(steering && contacts && bypass && firstArrival);
    if (mode === 'closed') assert.equal(centre, 0);
    else assert(centre);
    if (mode === 'toggle') assert(drain && firstClosed === 696 + drain && firstClosed <= 3000);
    for (const i of agents) assert(agent(i, 8) > 0);
    return {centre, bypass, firstArrival, firstClosed, drain, nearPeak, mostSlowed, steering, contacts,
            minSeparation:Math.sqrt(min2), maxDisplacement:Math.sqrt(max2), final:indices(13).map(stat)};
}

try { console.log(JSON.stringify(seed === 'stress' ? stress() : replay())); }
finally { api.blood_free(buffer, capacity); api.blood_free(s, api.px_size()); }
