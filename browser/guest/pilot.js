// QA only. Drive the same public snapshots and held controls as a player.
// Build a small visibility graph around solid rocks, never write game state.
import {Guest} from './host.js';

const plans = new WeakMap();
const distance = (a,b)=>Math.hypot(a.x-b.x,a.z-b.z);

function clear(a,b,rocks) {
  const x=b.x-a.x, z=b.z-a.z, size=x*x+z*z || 1;
  for (const r of rocks) {
    const t=Math.max(0,Math.min(1,((r.x-a.x)*x+(r.z-a.z)*z)/size));
    if ((a.x+t*x-r.x)**2+(a.z+t*z-r.z)**2<1.29**2) return false;
  }
  return true;
}

function route(goal,rocks) {
  const graph=[{...goal,cost:0}];
  for (const p of rocks) {
    for (let i=0;i<16;i++) {
      const point={x:p.x+1.4*Math.sin(i*Math.PI/8),z:p.z+1.4*Math.cos(i*Math.PI/8),cost:Infinity};
      if (Math.abs(point.x)<=11 && Math.abs(point.z)<=8 && clear(point,point,rocks)) graph.push(point);
    }
  }
  for (;;) {
    let next;
    for (const n of graph) if (!n.done && n.cost<(next?.cost??Infinity)) next=n;
    if (!next) return graph;
    next.done=true;
    for (const n of graph) if (!n.done) {
      const cost=next.cost+distance(n,next);
      if (n.cost>cost && clear(next,n,rocks)) n.cost=cost;
    }
  }
}

export function steer(guest) {
  if (guest.status!=='playing') return {};
  const hero=guest.objects.find(p=>p.kind==='player');
  const rocks=guest.objects.filter(p=>p.kind==='rock');
  const goals=guest.phase===2 ? guest.initial.filter(p=>p.kind==='player')
    : guest.objects.filter(p=>guest.phase===1 ? p.kind==='shrine' : p.kind==='firefly' && !p.flags);
  let plan=plans.get(guest);
  if (!plan || !goals.some(p=>p.id===plan.id)) {
    const target=goals.sort((a,b)=>distance(a,hero)-distance(b,hero))[0];
    if (!target) throw new Error('No active Lantern Vale objective');
    plan={id:target.id,graph:route(target,rocks)};
    plans.set(guest,plan);
  }
  let to, best=Infinity;
  for (const point of plan.graph) {
    const gap=distance(point,hero);
    if (gap<0.05 || gap+point.cost>=best || !clear(hero,point,rocks)) continue;
    to=point;
    best=gap+point.cost;
  }
  if (!to) throw new Error('No clear route to object '+plan.id);
  const d=distance(hero,to), x=(to.x-hero.x)/d, z=(to.z-hero.z)/d;
  const dash=!guest.cooldown && guest.objects.some(p=>p.kind==='wisp' && !p.flags &&
    distance(p,hero)<1.9 && (p.x-hero.x)*x+(p.z-hero.z)*z>0);
  return {x,z,dash};
}

export function pilot(module,instances,seed=1) {
  const game=new Guest(module,instances,seed);
  try {
    let banished=0;
    for (let i=0;i<3600 && game.status==='playing';i++) {
      game.step(1/30,steer(game));
      for (const event of game.events) if (event.type==='banish') banished++;
      game.events.length=0;
    }
    if (game.status!=='won') throw new Error('Lantern Vale pilot '+(game.status==='lost'?'lost':'timed out')+
      ' after '+game.collected+'/'+game.total+' fireflies');
    return {ticks:game.tick,score:game.score,health:game.health,collected:game.collected,banished};
  } finally {
    game.dispose();
  }
}
