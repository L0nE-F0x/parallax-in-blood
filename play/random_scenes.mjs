// Random scenes inside every range, for tests that must hold for any game.
// Ends of ranges come up often, because that is where limits disagree.
// `names` is the output of `bin/play schema`. The same seed gives the same scene.

export function dice(seed) {
  let s = (Math.imul(seed,2654435761)+12345)>>>0 || 1;
  const roll = () => { s ^= s<<13; s >>>= 0; s ^= s>>>17; s ^= s<<5; s >>>= 0; return s; };
  return { below:n=>roll()%n, chance:p=>roll()%10000<p*10000, pick:list=>list[roll()%list.length] };
}

/** Payload words of a random scene. Most of them start. */
export function randomScene(names,seed) {
  const d = dice(seed), role = n => names.roles.indexOf(n), column = n => names.components.findIndex(c=>c.name===n);
  const setting = n => names.settings.findIndex(s=>s.name===n), wild = d.chance(.4);
  const value = (low,high,usual) => d.chance(wild?.35:.05) ? d.pick([low,high]) : d.chance(.4) ? usual : low+d.below(high-low+1);
  const settings = names.settings.map(s=>s.default);
  names.settings.forEach((s,i)=>{ if (s.name && s.kind!=='colour' && s.kind!=='id' && d.chance(wild?.5:.25)) settings[i] = value(s.low,s.high,s.default); });
  if (d.chance(.7)) settings[setting('bound_cx')] = settings[setting('bound_cz')] = 0;
  // Many games must last, or nothing late is ever reached.
  if (d.chance(.6)) { settings[setting('health')] = 99; settings[setting('lives')] = 1+d.below(99); }
  if (d.chance(.6)) settings[setting('time_limit')] = 0;
  if (d.chance(.5)) settings[setting('win')] = 0;

  const count = d.chance(.1) ? 128 : 2+d.below(d.chance(.3)?100:25), wide = d.chance(.1) ? 1850 : 3+d.below(18);
  const items = [], parts = [], place = () => d.below(2*wide+1)-wide;
  const add = (kind,height,more) => {
    items.push([place(),place(),height,d.chance(.5)?0:d.below(360),kind==='player'?1:d.below(4),items.length+1]);
    const row = names.components.map(c=>c.default??0);
    row[0] = items.length; row[1] = role(kind);
    for (const [n,v] of Object.entries(more)) row[column(n)] = v;
    parts.push(row);
  };
  add('player',1+d.below(3),{scale:d.chance(.8)?100:value(10,1000,100)});
  const kinds = names.roles.filter(r=>r!=='player'), few = [d.pick(kinds),d.pick(kinds),d.pick(kinds)];
  while (items.length<count) {
    const kind = d.pick(d.chance(.4)?few:kinds), more = {};
    for (const c of names.components) if (!['id','role','link','tint','flags'].includes(c.name) && d.chance(.45)) more[c.name] = value(c.low,c.high,c.default);
    if (more.scale && d.chance(.8)) more.scale = 30+d.below(200);
    if (more.range && d.chance(.7)) more.range = d.below(200);
    if (more.period && d.chance(.7)) more.period = d.below(30);
    more.flags = (d.chance(.5) ? 0 : d.below(64)) | (kind==='shot' || (kind!=='spawner' && d.chance(.2)) ? 16 : 0);
    add(kind,d.chance(.1)?value(1,100,1):1+d.below(4),more);
  }
  const link = column('link'), flags = column('flags'), ids = f => parts.filter(f).map(p=>p[0]), is = (p,...list) => list.some(n=>p[1]===role(n));
  const shots = ids(p=>is(p,'shot')), doors = ids(p=>is(p,'door'));
  const templates = ids(p=>p[flags]&16 && !is(p,'player','spawner','door','goal','checkpoint'));
  for (const p of parts) {
    const from = is(p,'turret') ? shots : is(p,'spawner') ? templates : is(p,'key','switch') ? d.chance(.8)?doors:[] : null;
    if (from) { if (from.length) p[link] = d.pick(from); else if (is(p,'turret','spawner')) p[1] = 0; }
    else if (d.chance(.2)) p[link] = 1+d.below(count);
  }
  const attack = setting('attack');
  if (shots.length) settings[setting('shot')] = d.pick(shots); else if (settings[attack]===2) settings[attack] = 3;

  const subjects = {collected:['pickup','key','power','ally'],opened:['door'],pressed:['switch'],defeated:['enemy','turret','spawner','wall'],entered:['zone','goal','checkpoint']};
  if (names.events.includes('phase')) subjects.health = subjects.defeated;
  const objects = {open:p=>is(p,'door'),close:p=>is(p,'door'),show:p=>!is(p,'player'),hide:p=>!is(p,'player'),speed:p=>p[1]>0,spawn:p=>is(p,'spawner'),teleport:p=>!is(p,'player')};
  const rules = [];
  for (let n=d.chance(.5)?0:d.below(65);n>0;n--) {
    const event = 1+d.below(names.events.length-1), action = 1+d.below(names.actions.length-1);
    if (['win','lose'].includes(names.actions[action]) && d.chance(.9)) continue;
    const trade = /^(has|spend)_[a-d]$/.test(names.events[event]), offer = /^(buy|choose)/.test(names.events[event]);
    const kinds = trade || offer ? ['zone'] : subjects[names.events[event]];
    const who = kinds && d.chance(.6) ? ids(p=>is(p,...kinds)) : [];
    const what = objects[names.actions[action]] ? ids(objects[names.actions[action]]) : null;
    if (what && !what.length) continue;
    const row = [event,who.length?d.pick(who):0,d.chance(.4)?0:d.chance(.7)?d.below(50):value(0,1000000,1),action,what?d.pick(what):0,value(-9999,9999,1),d.below(32)];
    // A price is positive. Other events also use zero for a repeatable rule.
    if (trade) row[2] = value(1,9999,1);
    // Something for sale has a price and words. A choice is free.
    if (offer) { row[2] = names.events[event].startsWith('choose') ? 0 : 1+d.below(30); row[6] = 6+d.below(26); }
    if (names.events[event]==='landing') row[2] = d.below(401);
    if (names.events[event]==='footstep') row[2] = d.below(3);
    // This fixture is a plain grid with no world index. Removing streamed
    // scenery is legal only with an index. See test_route_history.py and
    // play/scenery_tests.blood for valid and invalid streamed targets.
    if (['remove_scenery','restore_scenery'].includes(names.actions[action])) continue;
    // set_jump and its like take what the setting takes.
    const set = names.settings.find(s=>s.name && 'set_'+s.name===names.actions[action]);
    if (set) row[5] = value(set.low,set.high,set.default);
    // A few phases, so that some are waited for.
    if (names.events[event]==='phase') { row[1] = d.below(4); row[2] = d.below(20); }
    if (names.events.includes('phase') && names.actions[action]==='phase' && d.chance(.9)) row[5] = d.below(4);
    if (names.actions[action]==='particle_burst') {
      row[5] = d.below(names.burst_presets.filter(n=>!n.startsWith('effect_')).length);
      if (d.chance(.5)) row[4] = 1+d.below(count);
    }
    // The light is one for the whole scene, a change takes no negative time and a flash none at all.
    if (names.actions[action].startsWith('light_')) { row[4] = 0; row[5] = Math.abs(row[5]); }
    if (names.actions[action]==='flash') row[4] = row[5] = 0;
    // A blow is about the player and whatever it meets. No row describes an effect here, so only presets fit.
    if (['blocked','struck','missed'].includes(names.events[event])) row[1] = 0;
    // Sounds have numbers from 1 to 64, at a placement or everywhere. A scene keeps at most eight loops.
    const least = {play:1,loop:1,stop:0,music:-1}[names.actions[action]];
    if (least!==undefined) {
      row[5] = d.chance(.8) ? least+d.below(4) : value(least,64,1);
      if (names.actions[action]!=='music' && d.chance(.5)) row[4] = 1+d.below(count);
      if (names.actions[action]==='loop') {
        const old = rules.filter(r=>r[3]===action), same = r => r[4]===row[4] && r[5]===row[5];
        if (!old.some(same) && new Set(old.map(r=>`${r[4]} ${r[5]}`)).size===8) { row[4] = old[0][4]; row[5] = old[0][5]; }
      }
    }
    rules.push(row);
  }
  // Some models are absurdly wide, up to the limit of the format.
  const extents = [5000,5000,2500,2000,20000,20000,3500,3500].map(e=>d.chance(.03)?value(0,20000000,e):e);
  return Int32Array.from([0x31475850,1,items.length,parts.length,rules.length,extents.length/2,...settings,...extents,...items.flat(),...parts.flat(),...rules.flat()]);
}
