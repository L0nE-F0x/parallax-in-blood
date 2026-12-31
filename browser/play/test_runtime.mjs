// The Wasm runtime against the native one. Needs bin/play and play.wasm.
import assert from 'node:assert/strict';
import {readFileSync, writeFileSync, mkdtempSync, rmSync} from 'node:fs';
import {execFileSync, spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {dice, randomScene} from '../../play/random_scenes.mjs';

const root = fileURLToPath(new URL('../../',import.meta.url));
const native = process.env.PARALLAX_PLAY || join(root,'bin/play');
const module = new WebAssembly.Module(readFileSync(new URL('./play.wasm',import.meta.url)));
assert.deepEqual(WebAssembly.Module.imports(module),[]);

export function guest() {
  const api = new WebAssembly.Instance(module).exports;
  api.__wasm_call_ctors?.();
  const size = api.px_abi(1), state = api.blood_alloc(size,16);
  const place = bytes => {
    const at = api.blood_alloc(Math.max(1,bytes.length),16);
    new Uint8Array(api.memory.buffer,at,bytes.length).set(bytes);
    return at;
  };
  const free = (at,bytes) => api.blood_free(at,Math.max(1,bytes.length));
  return {
    api,size,state,
    start(payload,seed) { const at=place(payload); const ok=api.px_start(state,at,payload.length,seed); free(at,payload); return ok; },
    tick(x,z,buttons) { return api.px_tick(state,x,z,buttons); },
    setting:k=>api.px_setting(state,k),
    points(payload) { const at=place(payload), yes=api.px_has_points(at,payload.length); free(at,payload); return yes; },
    digest() { return [1,0].map(h=>(api.px_digest(state,h)>>>0).toString(16).padStart(8,'0')).join(''); },
    load(data,payload) {
      const at=place(data), by=place(payload);
      const ok=api.px_load(state,at,data.length,by,payload.length);
      free(at,data); free(by,payload);
      return ok;
    },
    enter(payload,seed,carried) {
      const at=place(payload), by=place(carried), ok=api.px_enter(state,at,payload.length,seed,by);
      free(at,payload); free(by,carried);
      return ok;
    },
    carry() {
      const at=place(new Uint8Array(128)), ok=api.px_carry(state,at), out=new Uint8Array(api.memory.buffer,at,128).slice();
      free(at,out);
      assert.equal(ok,1);
      return out;
    },
    resume(data,payload,carried) {
      const at=place(data), by=place(payload), on=place(carried);
      const ok=api.px_resume(state,at,data.length,by,payload.length,on);
      free(at,data); free(by,payload); free(on,carried);
      return ok;
    },
    // What a save keeps, which is less than the memory without optional systems.
    bytes() {
      const n=api.px_dump_size(state), at=api.blood_alloc(n,16);
      assert.equal(api.px_dump(state,at,n),n);
      const out=new Uint8Array(api.memory.buffer,at,n).slice();
      api.blood_free(at,n);
      return out;
    },
  };
}

// play/samples as payloads, without GLBs: extents come from index.json.
export function payload(name) {
  const samples = join(root,'play/samples/');
  const rows = readFileSync(samples+name,'ascii').trimEnd().split('\n').map(r=>r.split(' '));
  const extents = JSON.parse(readFileSync(samples+'index.json','utf8')).extents;
  const [items,components,rules] = rows[2].map(Number);
  const words = [0x31475850,1,items,components,rules,extents.length/2,...rows[3],...extents];
  let at = 4;
  for (const r of rows.slice(at,at+=items)) words.push(...r.slice(0,6));
  for (const r of rows.slice(at,at+=components+rules)) words.push(...r);
  return new Uint8Array(Int32Array.from(words,Number).buffer);
}

// The same controls as `play trace`.
export function* controls(seed,ticks) {
  let dice = seed*2+1, x = 0, z = 0, keys = 0;
  for (let t=0;t<ticks;t++) {
    if (t%17===0) {
      dice = Number(BigInt(dice)*48271n%2147483647n);
      x = dice%201-100; z = Math.floor(dice/211)%201-100; keys = Math.floor(dice/44521)%8;
    }
    yield [x,z,keys];
  }
}

// play.digest over raw memory. Equal results mean the struct in memory and the
// order in play/save.blood are the same bytes.
function hash(bytes) {
  const v = new DataView(bytes.buffer,bytes.byteOffset), all = 0xffffffffffffffffn;
  let h = 14695981039346656037n;
  for (let i=0;i<bytes.length;i+=4) { h=((h^BigInt(v.getUint32(i,true)))*1099511628211n)&all; h^=h>>29n; }
  return h.toString(16).padStart(16,'0');
}

const abi = guest().api.px_abi;
assert.deepEqual([0,2,3,4,9].map(n=>abi(n)),[2,56,32,8,0]);
// host.js refuses more than 262144, and a project with own code adds 65560.
assert.ok(abi(1)<=262144-65560 && abi(1)%8===0,`State is ${abi(1)} bytes`);

const folder = mkdtempSync(join(tmpdir(),'px-play-'));
const samples = ['minimal','rich','runner','climb','waves','slide'], full = process.argv.includes('--all');
assert.equal(samples.map(n=>guest().points(payload(n+'.pxs'))).join(''),'111111','every sample gives points');
{
  // The same game with worthless gems has no score to show.
  const data = Buffer.from(payload('minimal.pxs')), at = n => data.readInt32LE(n*4), first = 54+at(5)*2+at(2)*6;
  for (let i=0;i<at(3);i++) data.writeInt32LE(0,(first+i*15+9)*4);
  assert.deepEqual([guest().start(data,1),guest().points(data),guest().points(new Uint8Array(4))],[1,0,0]);
}
try {
  for (const name of samples) {
    const data = payload(name+'.pxs'), file = join(folder,name);
    writeFileSync(file,data);
    for (const seed of [1,77]) {
      const want = JSON.parse(execFileSync(native,['trace',file,String(seed),'6000','50'],{encoding:'utf8',maxBuffer:1<<24}));
      const game = guest(), got = [];
      assert.equal(game.start(data,seed),1);
      let t = 0;
      for (const [x,z,keys] of controls(seed,6000)) {
        assert.equal(game.tick(x,z,keys),1);
        if (++t%50===0) got.push(game.digest());
      }
      const split = want.findIndex((d,i)=>d!==got[i]);
      assert.equal(split,-1,`${name} seed ${seed} differs by tick ${(split+1)*50}`);
      const view = new DataView(game.bytes().buffer);
      console.log(`ok ${name} seed ${seed}: 6000 ticks, status ${view.getUint32(4,true)}, tick ${view.getUint32(0,true)}`);
    }
  }

  // Save at any tick, load into a fresh module, continue to the same digests.
  for (const name of samples) {
    const data = payload(name+'.pxs'), whole = guest(), keys = [...controls(5,4000)];
    whole.start(data,5);
    for (let t=0;t<4000;) {
      const saved = whole.bytes(), other = guest();
      assert.equal(hash(saved),whole.digest());
      assert.equal(other.start(payload('waves.pxs'),9),1);
      assert.equal(other.load(saved,data),1,`${name} refuses its own save at tick ${t}`);
      assert.deepEqual(other.bytes(),saved);
      for (const end=t+333;t<end && t<4000;t++) { whole.tick(...keys[t]); other.tick(...keys[t]); }
      assert.equal(other.digest(),whole.digest());
      const damaged = saved.slice(); damaged[7*4] = 200; // count
      assert.equal(other.load(damaged,data),0);
      assert.equal(other.load(saved,payload(name==='rich'?'minimal.pxs':'rich.pxs')),0);
      assert.equal(other.digest(),whole.digest());
    }
    console.log(`ok ${name}: saved, loaded and continued 13 times`);
  }

  // Every word of a save, damaged in seven ways. Loading refuses it or the game
  // plays on. A trap would throw here and end the test. One word in eight is
  // tried, play/save_tests.blood adds every single field. `--all` tries every
  // word in every sample and takes some minutes.
  for (const name of full ? samples : ['rich']) {
    const data = payload(name+'.pxs'), whole = guest(), keys = [...controls(7,1300)];
    whole.start(data,3);
    for (let t=0;t<700;t++) whole.tick(...keys[t]);
    const good = whole.bytes(), game = guest();
    game.start(data,3);
    let loads = 0, taken = 0;
    const skip = at => !full && at%64>7;
    const attempt = change => {
      const bad = good.slice(); change(new DataView(bad.buffer)); loads++;
      if (!game.load(bad,data)) return;
      taken++;
      for (let t=700;t<1300;t++) assert.equal(game.tick(...keys[t]),1);
    };
    for (let at=0;at<good.length;at+=4) if (!skip(at)) for (const v of [0x80000000,0x7fffffff,0xffffffff]) attempt(d=>d.setUint32(at,v,true));
    for (let at=0;at<good.length;at+=8) if (!skip(at)) for (const v of [NaN,Infinity,-Infinity,Number.MAX_VALUE]) attempt(d=>d.setFloat64(at,v,true));
    assert.ok(taken>100 && taken<loads/3,`${name}: ${taken} of ${loads} damaged saves were accepted`);
    console.log(`ok ${name}: ${loads} damaged saves, ${taken} harmless ones play on, the rest are refused, no trap`);
  }

  // Whatever a game can reach, it can save and load: random scenes and controls,
  // a save at three random ticks each, and the same digest a second later.
  {
    const names = JSON.parse(execFileSync(native,['schema'],{encoding:'utf8'})), scenes = full ? 20000 : 800;
    const whole = guest(), other = guest();
    let saves = 0;
    for (let seed=1;seed<=scenes;seed++) {
      const data = Buffer.from(randomScene(names,seed).buffer), d = dice(seed+7);
      assert.equal(whole.start(data,seed),1,`random scene ${seed} does not start`);
      // Before the first tick no rule has changed a setting.
      for (let k=0;k<26;k++) assert.equal(whole.setting(k),new DataView(data.buffer,data.byteOffset).getInt32((6+k)*4,true));
      assert.equal(whole.setting(26),0);
      let keys = [0,0,0], t = 0;
      const both = (n,...games) => { for (let i=0;i<n;i++,t++) {
        if (t%17===0) keys = [d.below(201)-100,d.below(201)-100,d.below(256)]; // also offers
        for (const g of games) g.tick(...keys);
      } };
      for (let part=0;part<3;part++) {
        both(1+d.below(full?4000:1200),whole);
        assert.equal(other.start(data,1),1);
        assert.equal(other.load(whole.bytes(),data),1,`random scene ${seed} refuses its own save at tick ${t}`);
        both(120,whole,other);
        assert.equal(other.digest(),whole.digest(),`random scene ${seed} differs after its save before tick ${t}`);
        saves++;
      }
      // Now and then also against the native build.
      if (seed%50) continue;
      const file = join(folder,'random'), want = whole.start(data,seed) && [];
      writeFileSync(file,data);
      [...controls(seed,1500)].forEach((k,i)=>{ whole.tick(...k); if (i%50===49) want.push(whole.digest()); });
      assert.deepEqual(JSON.parse(execFileSync(native,['trace',file,String(seed),'1500','50'],{encoding:'utf8'})),want,`random scene ${seed} differs between native and Wasm`);
    }
    console.log(`ok ${scenes} random scenes load all of their ${saves} saves`);
  }

  // Several levels in one game, PLAY.md section 14: the native test player wins
  // three levels, the same controls give the same digests here, and a save in
  // the second level crosses both ways.
  {
    const levels = ['climb.pxs','rich.pxs','waves.pxs'].map(payload), none = new Uint8Array(128);
    const words = (...n) => Buffer.from(Uint32Array.from(n).buffer);
    const book = Buffer.concat([words(0x314c5850,1,3,...levels.map(l=>l.length)),...levels]);
    const file = join(folder,'book'), plan = join(folder,'book.json'), save = join(folder,'book.save');
    writeFileSync(file,book);
    const json = (...args) => JSON.parse(execFileSync(native,args.map(String),{encoding:'utf8',maxBuffer:1<<24}));
    const run = json('pilot',file,'--seed',4,'--plan-out',plan), steps = JSON.parse(readFileSync(plan)).levels;
    assert.deepEqual([run.status,run.level],['won',3]);
    const game = guest(), view = () => new DataView(game.bytes().buffer);
    const play = (list,from,to) => {
      let t = 0;
      for (const s of list) for (let i=0;i<s.ticks;i++) if (t++>=from && t<=to) game.tick(s.x,s.z,(s.dash?1:0)|(s.action?2:0)|(s.jump?4:0));
    };
    const pack = (level,ticks,score,carried) => {
      const rest = Buffer.concat([words(level,ticks,score,0),carried,game.bytes()]);
      return Buffer.concat([Buffer.from('PXSAVE03'),createHash('sha256').update(book).update(rest).digest(),rest]);
    };
    let carried = none, ticks = 0, score = 0;
    for (const [i,level] of levels.entries()) {
      assert.equal(game.enter(level,4,carried),1);
      if (!i) { const plain = guest(); plain.start(level,4); assert.deepEqual(game.bytes(),plain.bytes()); }
      if (i===1) {
        play(steps[1].steps,0,500);
        const mine = pack(2,ticks,score,carried);
        writeFileSync(save,mine);
        assert.equal(json('replay',file,plan,'--resume',save).digest,run.digest,'browser save on desktop');
        json('replay',file,plan,'--seed',4,'--save-at','2-500','--state',save);
        assert.deepEqual(readFileSync(save),mine);
        const state = game.bytes();
        // Into another module, and never without what was carried in.
        assert.equal(game.enter(levels[2],9,none),1);
        const other = game.bytes();
        // rich.pxs has 2 lives of its own and the run arrives with 1: allowed. An unknown version is not.
        assert.equal(game.resume(state,level,Uint8Array.from(carried,(v,k)=>k?v:9)),0);
        assert.equal(game.resume(state,levels[0],carried),0);
        assert.deepEqual(game.bytes(),other);
        assert.equal(game.resume(state,level,carried),1);
        play(steps[1].steps,500,Infinity);
      } else play(steps[i].steps,0,Infinity);
      assert.equal(game.digest(),run.levels[i].digest,`level ${i+1} differs`);
      ticks += view().getUint32(0,true); score += run.levels[i].score;
      carried = game.carry();
      assert.notDeepEqual(carried,none);
    }
    assert.deepEqual([ticks,score],[run.ticks,run.score]);
    assert.equal(game.enter(levels[0],4,none),1);
    assert.deepEqual(game.carry(),none);
    console.log(`ok three levels: ${ticks} ticks with the digests of the desktop, saves cross both ways`);
  }

  // The same through files: replay equals play, and a save crosses hosts both ways.
  const run = (...args) => JSON.parse(execFileSync(native,args.map(String),{encoding:'utf8',maxBuffer:1<<24}));
  const plan = join(folder,'plan.json'), save = join(folder,'game.save');
  for (const name of samples) {
    const data = payload(name+'.pxs'), file = join(folder,name), keys = [...controls(5,3000)];
    const steps = [];
    for (const [x,z,b] of keys) {
      const last = steps.at(-1);
      if (last && last.x===x && last.z===z && last.b===b) last.ticks++; else steps.push({ticks:1,x,z,b});
    }
    writeFileSync(plan,JSON.stringify({steps:steps.map(({ticks,x,z,b})=>({ticks,x,z,dash:!!(b&1),action:!!(b&2),jump:!!(b&4)}))}));
    const whole = run('replay',file,plan,'--seed',5), game = guest();
    game.start(data,5);
    for (let t=0;t<Math.min(130,whole.ticks-1);t++) game.tick(...keys[t]);
    const at = new DataView(game.bytes().buffer).getUint32(0,true);
    const pack = state => Buffer.concat([Buffer.from('PXSAVE02'),createHash('sha256').update(data).update(state).digest(),state]);
    writeFileSync(save,pack(game.bytes()));
    assert.equal(run('replay',file,plan,'--resume',save).digest,whole.digest,name+': browser save on desktop');
    const cut = run('replay',file,plan,'--seed',5,'--save-at',at,'--state',save);
    assert.equal(cut.digest,whole.digest);
    const stored = readFileSync(save), other = guest();
    assert.deepEqual(stored,pack(stored.subarray(40)));
    assert.equal(other.start(data,1),1);
    assert.equal(other.load(stored.subarray(40),data),1);
    for (let t=at;t<whole.ticks;t++) other.tick(...keys[t]);
    assert.equal(other.digest(),whole.digest,name+': desktop save in the browser');
    // The report follows the events: every hit is listed, and a win leaves nothing.
    assert.equal(whole.hurt.length,Math.min(64,whole.events.hit??0));
    assert.ok(whole.hurt.length===64 || whole.hurt.filter(h=>h.died).length>=whole.deaths);
    if (whole.status==='won') assert.deepEqual(whole.left,[]);
    console.log(`ok ${name}: saves cross between desktop and browser at tick ${at}`);
  }
  // The test player. Its plan replays to the same end in every style.
  for (const name of samples) for (const style of full ? run('schema').styles : ['careful','random']) {
    const file = join(folder,name), r = run('pilot',file,'--style',style,'--plan-out',plan);
    assert.equal(run('replay',file,plan).digest,r.digest,`${name} ${style} plan replays differently`);
    assert.deepEqual(r.warnings,[]);
    // One run may miss something. A run that did not win says nothing about it.
    assert.ok(Array.isArray(r.unused) && (r.status==='won' || !r.unused.length));
    assert.equal(r.reason!==undefined,r.status==='playing');
    assert.equal(r.unreachable!==undefined,r.reason==='unreachable');
  }
  // A sample nobody can win, or that wins itself, is a bug. Seeds must give
  // different runs, or five wins would be one win counted five times.
  const seeds = (name,style,n) => run('pilot',join(folder,name),'--style',style,'--seeds',n);
  for (const name of samples) {
    for (const style of ['expert','careful','reckless']) {
      const n = full ? 5 : 3, r = seeds(name,style,n);
      assert.equal(r.different,n,`${name} ${style}: only ${r.different} different runs`);
      // The samples need every door, key, switch and lift in them.
      assert.deepEqual([r.unused,r.warnings],[[],[]],`${name} ${style}`);
      if (style==='expert' || name==='waves') assert.ok(r.won>=n-1,`${name}: ${style} wins ${r.won} of ${n}`);
    }
    for (const style of ['idle','stand']) assert.equal(seeds(name,style,3).won,0,`${name} is won by ${style}`);
  }
  // Doing the same with the same result is one run, whatever the seed.
  assert.equal(seeds('waves','stand',10).different,1);
  console.log('ok the expert wins every sample in different ways, idle and stand win none, and plans replay');

  // The win rate follows the level: a 4 m gap with a jump that has time, with
  // one that leaves two ticks to press the button, and with one too short.
  const names = run('schema'), column = n => names.components.findIndex(c=>c.name===n);
  // Writes a payload. Each thing is [role, x, z, slot, height, yaw, components].
  const build = (file,settings,things) => {
    const set = names.settings.map(f=>f.default), items = [], parts = [], extents = [5000,5000,2500,2000,20000,20000];
    for (const [n,v] of Object.entries(settings)) set[names.settings.findIndex(f=>f.name===n)] = v;
    things.forEach(([role,x,z,slot,height,yaw,more],i)=>{
      items.push(x,z,height,yaw,slot,i+1);
      const row = names.components.map(c=>c.default??0); row[0] = i+1; row[1] = names.roles.indexOf(role);
      for (const [n,v] of Object.entries(more)) row[column(n)] = v;
      parts.push(...row);
    });
    writeFileSync(join(folder,file),new Uint8Array(Int32Array.from([0x31475850,1,things.length,things.length,0,3,...set,...extents,...items,...parts]).buffer));
  };
  {
    const gap = jump => {
      build('gap',{control:1,dash_speed:0,win:2,health:1,ground_style:5,jump,bound_x:300,bound_z:20},
        [['player',0,0,1,2,90,{}],['platform',0,0,2,1,0,{scale:50}],['platform',6,0,2,1,0,{scale:50}],['goal',6,0,2,1,0,{scale:25,lift:5}]]);
      return seeds('gap','expert',20).won;
    };
    const wins = [22,8,5].map(gap);
    assert.ok(wins[0]===20 && wins[1]>2 && wins[1]<18 && wins[2]===0,`wins by jump height: ${wins}`);
    console.log(`ok the win rate follows the level: ${wins.join(', ')} of 20`);
  }

  // The dearest scene there is: 120 platforms and jumps as wide as the world.
  // It once took minutes and half a gigabyte. The limits count processor time
  // and memory of this one process. It takes 8.5 to 9.1 s on the RTX 4050 laptop, more
  // when every core is busy, so 20 s leave room and still catch the old fault.
  {
    const far = [['player',0,0,1,2,0,{}],['pickup',150,150,1,1,0,{lift:500}]];
    for (let i=0;i<120;i++) far.push(['platform',i%11*30-165,Math.floor(i/11)*30-165,2,1,0,{}]);
    build('far',{win:1,bound_x:1850,bound_z:1850,jump:200,gravity:10,speed:500,health:99},far);
    for (const [style,...more] of full ? [['reckless'],['expert'],['careful'],['reckless','--seeds','50']] : [['reckless']]) {
      const r = spawnSync('sh',['-c','ulimit -t 20; ulimit -v 262144; exec "$0" "$@"',native,'pilot',join(folder,'far'),'--style',style,'--ticks','72000',...more],{encoding:'utf8'});
      assert.equal(r.status,0,`${style} ${more} was stopped by ${r.signal ?? r.stderr}`);
      const report = JSON.parse(r.stdout);
      if (more.length) {
        assert.ok(report.of>0 && report.of<50 && report.of===report.runs.length);
        assert.deepEqual(report.warnings.map(w=>w.code),['stopped_early']);
      }
    }
    console.log('ok the dearest scene stays below 10 seconds and 256 MB');
  }

  // The balance of waves: walking in circles while shooting wins.
  const field = join(folder,'waves'), won = (n,play) => Array.from({length:n},(_,i)=>play(i+1)).filter(r=>r.status==='won').length;
  writeFileSync(plan,JSON.stringify({steps:Array.from({length:270},(_,i)=>{
    const a = i*Math.PI/4; return {ticks:40,x:Math.round(100*Math.sin(a)),z:Math.round(100*Math.cos(a)),action:true}; })}));
  assert.ok(won(3,seed=>run('replay',field,plan,'--seed',seed))>=2,'walking in circles loses waves');
  // Without the turrets nothing reaches a player who only shoots, and the report says so.
  const patched = (name,edit) => {
    const from = readFileSync(join(folder,name)), w = new Int32Array(from.buffer.slice(from.byteOffset,from.byteOffset+from.length));
    edit(w,6+48+w[5]*2+w[2]*6);
    writeFileSync(join(folder,'patched'),new Uint8Array(w.buffer));
    return run('pilot',join(folder,'patched'),'--style','expert').warnings.map(v=>v.code);
  };
  let turrets = 0;
  assert.deepEqual(patched('waves',(w,at)=>{ for (let i=at;i<at+w[3]*15;i+=15) if (w[i+1]===12) { w[i+6] = 1; turrets++; } }),['stand_and_attack']);
  assert.equal(turrets,2);
  assert.deepEqual(patched('minimal',w=>{ w[6+17] = 10; w[6+18] = 1; }),['plays_itself']);
  console.log('ok waves wants a moving player, and games that ask nothing are named');
  // Something out of reach is named.
  const sealed = readFileSync(join(folder,'minimal')), words = new Int32Array(sealed.buffer.slice(sealed.byteOffset,sealed.byteOffset+sealed.length));
  const lift = 6+48+words[5]*2+words[2]*6+15+13;
  assert.equal(words[lift-13],2); words[lift] = 90; // the gem, now 9 m up
  writeFileSync(join(folder,'sealed'),new Uint8Array(words.buffer));
  const stuck = run('pilot',join(folder,'sealed'),'--style','expert');
  assert.deepEqual([stuck.status,stuck.reason,stuck.unreachable],['playing','unreachable',[2]]);
  // Without any way to win it says that, in every style that plays.
  const vain = new Int32Array(new Uint8Array(readFileSync(join(folder,'minimal'))).buffer); vain[6+19] = 0;
  writeFileSync(join(folder,'vain'),new Uint8Array(vain.buffer));
  for (const style of ['expert','careful','reckless']) {
    const r = run('pilot',join(folder,'vain'),'--style',style);
    assert.deepEqual([r.status,r.reason,r.why.map(w=>w.id)],['playing','no_goal',[0]]);
    assert.match(r.why[0].because,/^Nothing wins this game/);
  }

  // Bad input is refused with one sentence, never a report.
  const refuse = (text,why,...more) => {
    writeFileSync(plan,text);
    const r = spawnSync(native,['replay',join(folder,'rich'),plan,...more],{encoding:'utf8'});
    assert.equal(r.status,2,text); assert.equal(r.stdout,''); assert.match(r.stderr,why); assert.equal(r.stderr.trim().split('\n').length,1);
  };
  const good = '{"steps":[{"ticks":5}]}';
  refuse('[1',/not valid JSON/); refuse('{}',/list named steps/); refuse('{"steps":[]}',/1 to 20000 steps/);
  refuse('{"steps":[3]}',/Step 0 must be an object/); refuse('{"steps":[{"x":1}]}',/needs ticks/);
  refuse('{"steps":[{"ticks":1.5}]}',/ticks/); refuse('{"steps":[{"ticks":1,"x":101}]}',/-100 to 100/);
  refuse('{"steps":[{"ticks":1,"jmp":true}]}',/unknown field jmp/); refuse('{"steps":[{"ticks":1,"dash":1}]}',/true or false/);
  refuse('{"steps":[{"ticks":72000},{"ticks":1}]}',/72000/); refuse('{"steps":[{"ticks":5}],"status":"win"}',/won, lost or playing/);
  refuse(good,/Unknown option/,'--sed','3'); refuse(good,/--seed must/,'--seed','-3'); refuse(good,/belong together/,'--save-at','3');
  refuse(good,/nothing was saved/,'--save-at','9','--state',join(folder,'none'));
  writeFileSync(save,Buffer.alloc(41552)); refuse(good,/damaged or belongs/,'--resume',save);
  for (const args of [['--style','bold'],['--seeds','0'],['--seeds','51'],['--seeds','2','--plan-out',plan],['--ticks','0'],['--ticks','72001'],['--speed','2']]) {
    assert.equal(spawnSync(native,['pilot',join(folder,'rich'),...args]).status,2);
  }
  const early = Buffer.alloc(41552); early.write('PXSAVE01'); writeFileSync(save,early); refuse(good,/earlier test version.*Start a new game/,'--resume',save);
  const none = readFileSync(join(folder,'minimal')); none.writeInt32LE(0,8); writeFileSync(join(folder,'none'),none);
  assert.match(spawnSync(native,['pilot',join(folder,'none')],{encoding:'utf8'}).stderr,/^A game needs 1 to 128 placements/);
  console.log('ok replay refuses bad plans, options and saves');

  // check says what surely cannot work, and apart from that what it doubts.
  const scene = join(folder,'scene.pxs'), glb = join(root,'browser/samples/orb.glb');
  const verdict = edit => {
    writeFileSync(scene,edit(readFileSync(join(root,'play/samples/minimal.pxs'),'utf8')));
    const r = run('check',scene,glb,glb,glb,glb);
    assert.deepEqual(Object.keys(r),['ok','issues','warnings']);
    for (const i of [...r.issues,...r.warnings]) assert.deepEqual(Object.keys(i),['code','id','message']);
    return [r.ok,r.issues.map(i=>i.code),r.warnings.map(i=>i.code)];
  };
  // The first two settings are control and speed. The dash is the fourth.
  assert.deepEqual(verdict(t=>t),[true,[],[]]);
  assert.deepEqual(verdict(t=>t.replace('\n0 55 60 180 22 150 0 ','\n0 0 60 0 22 150 20 ')),[true,[],['cannot_move']]);
  assert.deepEqual(verdict(t=>t.replace('\n0 55 60 180 22 150 0 ','\n0 0 60 0 22 150 0 ')),[false,['cannot_move'],[]]);
  assert.deepEqual(verdict(t=>t.slice(0,60)),[false,['format'],[]]);
  console.log('ok check tells issues from warnings');
} finally { rmSync(folder,{recursive:true}); }
console.log('PASS native and Wasm digests match, saves continue');
