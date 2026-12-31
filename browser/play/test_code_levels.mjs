// Built from the same project as the custom pilot test. Use the actual
// browser Run and save paths with a new WebAssembly instance on every load.
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {initPlay,WON} from './host.js';
import {Run} from './levels.js';
import {format,sha256} from './save.js';

const [play,wasm,payload,plan,save,older,expected]=process.argv.slice(2);
const open=initPlay(readFileSync(wasm)),file=new Uint8Array(readFileSync(payload));
const seed=23,run=new Run(open,file,seed),codec=format(file,run.count);
const native=(...args)=>JSON.parse(execFileSync(play,['replay',payload,plan,'--seed',String(seed),...args]));
const full=native();
const tick=(r,until)=>{for(let i=r.game.tick;i<until;i++)r.game.advance(0,0,0);};
const match=(where,record)=>{
  const bytes=codec.pack(record);
  native('--save-at',where,'--state',save);
  assert.deepEqual(bytes,new Uint8Array(readFileSync(save)),where+' identical across hosts');
  return bytes;
};
try{
  if(older){
    const previous=new Uint8Array(readFileSync(older)),fresh=new Uint8Array(readFileSync(expected));
    const at=run.count===1?'0':'2-0';
    assert.ok(run.load(codec.unpack(previous)));
    assert.equal(run.game.tick,55);
    assert.deepEqual(codec.pack(run.record),fresh,'continued game matches the new format');
    run.again();
    assert.equal(run.game.tick,0);
    match(at,run.record);
    tick(run,55);
    assert.deepEqual(codec.pack(run.record),fresh,'retry starts with the upgraded previous win');
    tick(run,96);
    if(run.count>1){run.next();tick(run,96);}
    assert.equal(run.game.status,WON);
    assert.equal(run.game.digest(),full.digest);
  }else exercise();
}finally{run.dispose();}

function exercise(){
  for(let level=1;level<=run.count;level++){
    const initial=run.game.digest();
    assert.equal(run.game.tick,0);
    match(level+'-0',run.record);
    tick(run,55);
    const halfway=run.game.digest(),bytes=match(level+'-55',run.record);
    const other=new Run(open,file,99);
    try{
      assert.equal(other.load(codec.unpack(bytes)),true);
      assert.equal(other.game.digest(),halfway);
      other.again();
      assert.equal(other.game.digest(),initial,'retry from earlier win');
      tick(other,55);
      assert.equal(other.game.digest(),halfway,'no rewound rewards');
      // A trap invalidates the module. Loading must not try to take a
      // backup from the discarded memory before opening a fresh instance.
      assert.throws(()=>other.game.advance(97,0,0));
      assert.equal(other.record,null);
      assert.ok(other.load(codec.unpack(bytes)));
      assert.equal(other.game.digest(),halfway,'checkpoint after a trap');
      // A damaged image of either Game must not replace this run, even
      // when it has been wrapped again by a tool that knows the checksum.
      for(const i of [...(level>1?[184,188,192,196]:[]),bytes.length-65552,bytes.length-65548,bytes.length-1]){
        const bad=bytes.slice();bad[i]^=1;
        const all=new Uint8Array(file.length+bad.length-40);
        all.set(file);all.set(bad.subarray(40),file.length);bad.set(sha256(all),8);
        const parsed=codec.unpack(bad);
        if(parsed)assert.equal(other.load(parsed),false,whereFor(i));
        assert.equal(other.game.digest(),halfway,'bad save changed the game');
        assert.equal(other.at.level,level);
      }
      function whereFor(i){return 'bad save byte '+i+' in level '+level;}
    }finally{other.dispose();}
    tick(run,96);
    assert.equal(run.game.status,WON);
    assert.equal(run.game.digest(),full.levels[level-1].digest);
    if(level<run.count){
      const before=run.game.digest();
      const card=match((level+1)+'-0',run.ahead());
      assert.equal(run.game.digest(),before,'writing the next save changed the visible level');
      run.next();
      assert.deepEqual(codec.pack(run.record),card);
      writeFileSync(save,card);
      assert.equal(native('--resume',save).digest,full.digest);
    }
  }
  assert.equal(run.total.score,6384);
  assert.equal(run.total.ticks,288);
  run.start(seed);
  assert.equal(run.at.level,1);
  match('1-0',run.record);
}
