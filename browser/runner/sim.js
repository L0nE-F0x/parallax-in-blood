// Host adapter for the Blood runner. Typed marker validation and memory
// marshalling live here. All per-tick gameplay runs in runner.wasm.
const names = ['', 'coin', 'magnet', 'shield', 'double', 'train', 'barrier',
  'gate', 'left', 'right', 'jump', 'slide', 'block', 'crash'];
const inputCodes = new Map(names.slice(8, 12).map((key, i) => [key, 8+i]));
const scalars = ['time','distance','speed','pending','x','jump','slide','lean',
  'air','duck','buffer','magnet','shield','double','points','score'];
const sectionSize = 16, patternSize = 56, entitySize = 48, rowSize = 32, signalSize = 32;
const entitiesAt = 176, rowsAt = entitiesAt + 96*entitySize, signalsAt = rowsAt + 8*rowSize;
const stateSize = signalsAt + 96*signalSize;

let program;

export function initRunner(bytes) {
  const module = bytes instanceof WebAssembly.Module ? bytes : new WebAssembly.Module(bytes);
  if (WebAssembly.Module.imports(module).length) throw new Error('Runner must be self-contained');
  const probe = new WebAssembly.Instance(module).exports;
  probe.__wasm_call_ctors?.();
  const strides = [stateSize,sectionSize,patternSize,entitySize,rowSize,signalSize];
  if (!probe.memory || !probe.px_start || !probe.px_step || !probe.px_input ||
      !probe.blood_alloc || !probe.blood_free || !probe.px_stride ||
      strides.some((bytes,i) => probe.px_stride(i) !== bytes)) {
    throw new Error('Mismatched Blood runner ABI');
  }
  program = module;
}

// Group names identify reusable sections. Game roles are explicit fields.
// Renaming, skinning or changing the slot of a model never rewrites its role.
export function compileCourse(instances) {
  const invalid = why => { throw new Error('Invalid Railrift course: ' + why); };
  if (!Array.isArray(instances)) invalid('expected markers');
  const groups = new Map(), seen = new Set();
  let total = 0;
  for (const item of instances) {
    if (!item || typeof item.group !== 'string') invalid('missing group');
    if (!item.group.startsWith('Track/') && item.group !== 'Track') continue;
    const section = /^Track\/(\w+)$/.exec(item.group)?.[1];
    const {id,x,z,kind,guide} = item;
    const type = names.indexOf(kind);
    if (!section || !Number.isInteger(id) || id < 1 || id > 0xffffffff ||
        seen.has(id) || ![-3,0,3].includes(x) || !Number.isFinite(z) ||
        type < 1 || type > 7 || typeof guide !== 'boolean') invalid('bad marker ' + id);
    seen.add(id);
    if (!groups.has(section)) groups.set(section,new Map());
    const rows = groups.get(section);
    if (!rows.has(z)) {
      if (++total > 4096 || groups.size > 256) invalid('course capacity exceeded');
      rows.set(z,{z,marks:[],guide:-1});
    }
    const row = rows.get(z);
    if (row.marks.some(mark => mark.x === x)) invalid('overlap at ' + id);
    if (guide) {
      if (kind === 'train' || row.guide !== -1) invalid('bad guide ' + id);
      row.guide = row.marks.length;
    } else if (type <= 4) invalid('pickup without guide ' + id);
    row.marks.push({x,type,id});
  }
  if (!groups.has('Launch') || groups.size < 2) invalid('missing sections');
  const sections = new Map();
  for (const name of ['Launch', ...[...groups.keys()].filter(key => key !== 'Launch')]) {
    const rows = [...groups.get(name).values()].sort((a,b) => b.z-a.z);
    rows.forEach((row,i) => {
      row.gap = i ? (rows[i-1].z-row.z)*10 : 40;
      if (row.guide < 0 || row.gap < 40 || row.gap > 80) invalid('unsafe row in ' + name);
    });
    sections.set(name,rows);
  }
  return sections;
}

// The compiler emits a freestanding module. Each run gets a private
// instance, so a second game or preview can advance independently.
export class Run {
  #wasm;
  #ptr;
  #bytes;
  #args;
  #sections;
  #view;

  constructor(instances, seed=1) {
    this.patterns = compileCourse(instances);
    if (!program) throw new Error('Call initRunner before constructing a Run');
    const wasm = this.#wasm = new WebAssembly.Instance(program).exports;
    wasm.__wasm_call_ctors?.();
    const list = this.#sections = [...this.patterns.keys()];
    const count = list.reduce((n,name) => n+this.patterns.get(name).length,0);
    const patternsAt = stateSize + list.length*sectionSize;
    const bytes = this.#bytes = patternsAt + count*patternSize;
    const base = this.#ptr = wasm.blood_alloc(bytes,16) >>> 0;
    if (!base) throw new Error('Blood runner allocation failed');
    this.#args = [base,base+stateSize,list.length,base+patternsAt,count];
    const v = new DataView(wasm.memory.buffer,base,bytes);
    let rowIndex = 0;
    list.forEach((name,i)=>{
      const rows = this.patterns.get(name);
      const offset = stateSize + i*sectionSize;
      v.setUint32(offset,rowIndex,true);
      v.setUint32(offset+4,rows.length,true);
      v.setFloat64(offset+8, name === 'Chicane' || name === 'Skyhook' ? 700 : 0, true);
      for (const row of rows) {
        const at = patternsAt + rowIndex++*patternSize;
        v.setFloat64(at,row.gap,true);
        v.setUint32(at+8,row.guide,true);
        v.setUint32(at+12,row.marks.length,true);
        row.marks.forEach(({x,type,id},j)=>{
          const dst = at+16+j*12;
          v.setInt32(dst,x/3,true);
          v.setUint32(dst+4,type,true);
          v.setUint32(dst+8,id,true);
        });
      }
    });
    if (wasm.px_start(...this.#args,seed >>> 0) !== 1) {
      this.dispose();
      throw new Error('Blood rejected the course tables');
    }
    this.entities = [];
    this.rows = [];
    this.events = [];
    this.#read(true);
  }

  input(key) {
    const command = inputCodes.get(key);
    if (!this.#wasm || this.dead || !command) return;
    this.#wasm.px_input(this.#ptr,command);
    this.#read(false);
  }

  step(dt=1/120) {
    if (!this.#wasm || this.dead || !Number.isFinite(dt) || dt <= 0) return;
    this.#wasm.px_step(...this.#args,dt);
    this.#read(true);
  }

  dispose() {
    if (this.#wasm) this.#wasm.blood_free(this.#ptr,this.#bytes);
    this.#wasm = this.#view = undefined;
  }

  #read(world) {
    const memory = this.#wasm.memory.buffer;
    if (this.#view?.buffer !== memory) this.#view = new DataView(memory,this.#ptr,stateSize);
    const v = this.#view;
    for (let i=0;i<scalars.length;i++) this[scalars[i]] = v.getFloat64(i*8,true);
    this.tick = v.getUint32(128,true);
    this.rng = v.getUint32(132,true);
    this.lane = v.getInt32(136,true);
    this.coins = v.getUint32(140,true);
    this.reason = names[v.getUint32(144,true)];
    this.dead = !!this.reason;
    this.section = this.#sections[v.getUint32(148,true)];
    this.direction = v.getInt32(152,true);
    this.index = v.getUint32(156,true);
    this.serial = v.getUint32(160,true);
    const entities = v.getUint32(164,true), rows = v.getUint32(168,true), signals = v.getUint32(172,true);
    if (entities > 96 || rows > 8 || signals > 96) throw new Error('Invalid runner snapshot');
    for (let i=0;i<signals;i++) {
      const a = signalsAt + i*signalSize;
      if (this.events.length >= 96) this.events.shift();
      this.events.push({type:names[v.getUint32(a+24,true)],x:v.getFloat64(a,true),
        y:v.getFloat64(a+8,true),z:v.getFloat64(a+16,true)});
    }
    if (!world) return;
    // The engine compacts in creation order. Preserve object identity across
    // snapshots so the camera, AI and effects can safely follow one row.
    let j = 0;
    for (let i=0;i<entities;i++) {
      const a = entitiesAt + i*entitySize;
      const id = v.getUint32(a+32,true);
      while (j<this.entities.length && this.entities[j].id < id) j++;
      let e;
      if (this.entities[j]?.id === id) e = this.entities[j++];
      else e = {id,kind:names[v.getUint32(a+36,true)],distance:v.getFloat64(a+24,true),
        sourceId:v.getUint32(a+40,true) || undefined};
      e.x = v.getFloat64(a,true);
      e.y = v.getFloat64(a+8,true);
      e.z = v.getFloat64(a+16,true);
      this.entities[i] = e;
    }
    this.entities.length = entities;
    j = 0;
    for (let i=0;i<rows;i++) {
      const a = rowsAt + i*rowSize;
      const distance = v.getFloat64(a,true);
      while (j<this.rows.length && this.rows[j].distance < distance) j++;
      const row = this.rows[j]?.distance === distance ? this.rows[j++] : {
        distance,lane:v.getInt32(a+8,true),action:names[v.getUint32(a+12,true)] || null,
        section:this.#sections[v.getUint32(a+16,true)],
        sourceId:v.getUint32(a+24,true),direction:v.getInt32(a+28,true)};
      if (v.getUint32(a+20,true)) row.cleared = true;
      this.rows[i] = row;
    }
    this.rows.length = rows;
  }
}
