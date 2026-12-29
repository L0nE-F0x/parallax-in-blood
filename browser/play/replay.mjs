// Run a recorded plan through the browser's own host, without a page.
// usage: node replay.mjs MODULE.wasm PAYLOAD PLAN.json [--seed N] [--trace N]
//        [--save-at T --state FILE] [--resume FILE]
// With levels T is LEVEL-TICK, such as 2-600. The report matches
// `bin/play replay`, except for `left`, which only the rules know.
import {readFileSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {EVENT_NAMES,initPlay,LOST,PLAYING,WON} from './host.js';
import {moment,Run} from './levels.js';
import {format} from './save.js';
import {player,readPlan,readRun} from './plan.js';

// Adding 0 turns -0 into the 0 that bin/play prints.
const tenth=v=>Math.trunc(v*10+(v<0?-.5:.5))+0,status=game=>['playing','won','lost'][game.status];
// One level from where the game stands to the end of its steps.
function level(game,plan,trace,mark){
  const controls=player(plan),counts=EVENT_NAMES.map(()=>0),digests=[],hurt=[],from=game.tick;
  let taken=0,deaths=0,missed=0;
  game.observeHits();
  const look=()=>{
    const log=game.hitLog();
    let hit=0;
    if(log)missed+=log[1];
    for(let i=0;i<game.eventCount;i++){
      const {code,id,x,y,z}=game.events[i];
      if(code<counts.length)counts[code]++;
      if(EVENT_NAMES[code]==='hit'){
        const row={tick:game.tick,id,x:tenth(x),y:tenth(y),z:tenth(z),died:game.health===0||game.status===LOST&&id===0};
        if(log&&hit<log[0]){
          const k=2+5*hit++,contact=log[k+1]>>>0,rule=log[k+2];
          row.cause=['unknown','hazard','enemy','shot','fall','ground','rule','time_limit'][log[k]];
          row.health_before=log[k+3];row.health_after=log[k+4];row.damage=row.health_before-row.health_after;
          row.died=row.cause!=='time_limit'&&row.health_after===0;
          if(contact&&contact!==id)row.contact_id=contact;
          if(rule>=0)row.rule=rule;
        }
        if(hurt.length===64){hurt.pop();missed++;}
        hurt.push(row);
      }
    }
    game.eventCount=0;
    // Tick 0 is what a title screen shows. A resumed run starts with its next mark.
    if(trace&&game.tick%trace===0&&(game.tick>from||!from))digests.push({tick:game.tick,digest:game.digest()});
    mark();
  };
  look();
  while(game.tick<plan.ticks&&game.status===PLAYING){
    const {health,lives}=game,c=controls(game.tick);
    if(!game.advance(c.x,c.z,c.buttons))throw new Error('Replay needs all world squares loaded in advance');
    if(game.lives<lives)deaths++;
    taken+=Math.max(0,health-game.health);
    look();
  }
  const me=game.find([...game.info.components.values()].find(c=>c.roleName==='player').id);
  const events=Object.fromEntries(EVENT_NAMES.map((n,i)=>[n,counts[i]]).filter(e=>e[0]&&e[1]));
  const report={status:status(game),ticks:game.tick,score:game.score,health:game.health,lives:game.lives,collected:game.collected,
    total:game.total,defeated:game.defeated,enemies:game.enemies,...(game.totals()??{damage_taken:taken,deaths}),events,hurt,
    at:{x:tenth(game.now.x[me]),y:tenth(game.now.y[me]),z:tenth(game.now.z[me])},digest:game.digest()};
  if(game.lossCode)report.loss_reason=game.lossCode;
  if(missed)report.hurt_more=missed;
  if(trace)report.trace=digests;
  return report;
}
export function replay(open,file,source,{seed,trace=0,saveAt,resume,worlds}={}){
  const run=new Run(open,file,1,worlds),{game,several,count}=run,plan=several?readRun(source,count):readPlan(source);
  const store=format(file,count),until=saveAt===undefined?null:several?moment(saveAt,count):{level:1,tick:Number(saveAt)};
  if(until&&!Number.isInteger(until.tick))throw new Error('A save needs a tick');
  let saved;
  const mark=()=>{if(until&&run.at.level===until.level&&game.tick===until.tick)saved=store.pack(run.record);};
  try{
    run.start(seed??plan.seed);
    if(resume){
      const record=store.unpack(resume);
      if(!record||!run.load(record))throw new Error('This save does not belong to the game or is damaged');
    }
    if(!several){
      const report=level(game,plan,trace,mark);
      return {report:planned(report,plan),saved};
    }
    const levels=[];
    for(;;){
      const entry=trace&&game.tick===0?{entry:game.levelEntry()}:{};
      levels.push({...entry,...level(game,plan.parts[run.at.level-1],trace,mark),level:run.at.level});
      if(game.status!==WON||run.at.level===count)break;
      run.next();
    }
    const {ticks,score}=run.total;
    return {report:planned({status:status(game),level:run.at.level,level_count:count,ticks,score,health:game.health,lives:game.lives,
      digest:game.digest(),levels,...(game.lossCode?{loss_reason:game.lossCode}:{})},plan),saved};
  }finally{run.dispose();}
}
function planned(report,plan){
  if(plan.status||plan.score!==undefined)
    report.as_planned=(!plan.status||plan.status===report.status)&&(plan.score===undefined||report.score>=plan.score);
  return report;
}

if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  try{
    const [module,payload,plan,...rest]=process.argv.slice(2),options={};
    if(!plan||rest.length%2)throw new Error('Usage: node replay.mjs MODULE.wasm PAYLOAD PLAN.json [--seed N] [--trace N] [--save-at T --state FILE] [--resume FILE]');
    for(let i=0;i<rest.length;i+=2){
      const [key,value]=rest.slice(i,i+2);
      if(key==='--seed'||key==='--trace'){
        if(!/^\d+$/.test(value))throw new Error(key+' needs a whole number');
        options[key.slice(2)]=Number(value);
      }else if(key==='--save-at'){
        if(!/^\d+(-\d+)?$/.test(value))throw new Error('--save-at needs a tick, or LEVEL-TICK with levels');
        options.saveAt=value;
      }else if(key==='--state')options.file=value;
      else if(key==='--resume')options.resume=new Uint8Array(readFileSync(value));
      else throw new Error('Unknown option '+key);
    }
    if((options.saveAt===undefined)!==(options.file===undefined))throw new Error('Use --save-at and --state together');
    const {report,saved}=replay(initPlay(readFileSync(module)),new Uint8Array(readFileSync(payload)),
      JSON.parse(readFileSync(plan,'utf8')),options);
    if(options.file){
      if(!saved)throw new Error('The game ended before the save tick');
      writeFileSync(options.file,saved,{flag:'wx'});
    }
    process.stdout.write(JSON.stringify(report)+'\n');
  }catch(error){console.error(error.message);process.exitCode=1;}
}
