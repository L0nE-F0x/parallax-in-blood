// Railrift couriers. Each articulated part batches its shells, trim and decals
// into a single indexed mesh. The screens use a separate unlit material.
import {Node} from '../engine/scene.js';
import {Part,solveHinge} from './rig.js';

const PI = Math.PI, TAU = PI * 2;
const { sin, cos, abs, max, min } = Math;
const mix = (a, b, t) => a + (b - a) * t;
const clamp = x => Math.max(0, Math.min(x, 1));
const palettes = [
  // Enamel, midtone, cloth, accent, visor pixels, screen edge, inner ear
  [0xff6916,0xd33711,0x00e2dc,0xffd44e,0x71fff1,0x1d5b75,0xffce44],
  [0x19d8ff,0x2059e7,0xffdc47,0xf3ff96,0xf8ff5c,0x394675,0x1652dc],
  [0xff377d,0x7529c8,0xaf50ff,0xffbc4f,0xffdc57,0x5f365d,0xff90df],
];
const shell=0xfff9eb, snow=0xffffff, ink=0x101a31, suit=0x202d48, rubber=0x080e1c;
const alloy=0x647796, silver=0xa3bfd1, lens=0x071129;
function makeHelmet(parent,index,palette) {
  const [paint,dark,,accent,pixels,edge,inset]=palette;
  const head=new Part(parent,'Helmet',0,.582,-.012);
  // Broad chibi shell and rolled chin guard, wrapped around a smoked HUD.
  head.form(paint,0,0,0,[
    [-.259,.144,.159,0,.024,suit],[-.246,.216,.213,0,.024,dark],
    [-.17,.315,.274,0,.030],[-.04,.36,.326,0,.026],
    [.11,.355,.325,0,.023],[.19,.333,.312,0,.021],
    [.235,.29,.277,0,.018],[.277,.206,.20,0,.013],
    [.292,.123,.13],[.296,.025,.026]
  ],.76,32);
  head.form(shell,0,0,0,[
    [-.252,.182,.15,0,-.078,silver],[-.229,.249,.175,0,-.085],
    [-.17,.315,.19,0,-.103],[-.077,.336,.18,0,-.116],
    [.046,.33,.19,0,-.107],[.084,.316,.145,0,-.092]
  ],.56,24);
  head.form(rubber,0,0,0,[
    [-.19,.122,.075,0,-.242],[-.173,.236,.105,0,-.209],
    [-.114,.32,.142,0,-.19],[.013,.355,.155,0,-.187],
    [.113,.339,.149,0,-.189],[.167,.279,.13,0,-.19],[.191,.15,.115,0,-.17]
  ],.53,32);
  head.form(lens,0,0,0,[
    [-.172,.15,.06,0,-.264,edge],[-.156,.228,.109,0,-.216],
    [-.099,.315,.15,0,-.201],[.018,.34,.147,0,-.207,0x0d1833],
    [.069,.335,.144,0,-.208,0x15243f],[.083,.332,.141,0,-.209,0x233453],
    [.115,.315,.143,0,-.198,0x304764],[.155,.26,.126,0,-.201,0x3c5675],
    [.17,.166,.085,0,-.229,0x284562]
  ],.54,32,null,true);
  // Profiled rim at the forehead, crown stripe and a rear ID badge.
  head.form(paint,0,0,0,[
    [.133,.344,.196,0,-.046,dark],[.155,.348,.223,0,-.086],
    [.177,.33,.229,0,-.094],[.218,.308,.224,0,-.062],[.235,.27,.212,0,-.049]
  ],.62,28);
  head.form(shell,0,0,0,[
    [.154,.045,.294,0,-.045],[.188,.053,.324,0,-.01],
    [.245,.063,.294,0,.012],[.288,.062,.225,0,.016],
    [.305,.061,.138],[.308,.053,.028]
  ],.19,20);
  const eyes=new Part(head,'Optics',0,-.021,-.351);
  const ears=[];
  for(const side of [-1,1]){
    const hand=side===1 ? 'L' : 'R';
    const eyeX=side*.126;
    const eyeTilt=index===2 ? -.31 : index===1 ? .036 : -.09;
    // Pair of inset OLED light bars, opal highlights and shadowed cheeks.
    eyes.ball(edge,eyeX,0,.003,.046,.077,.009,.7,[0,0,side*eyeTilt],true);
    eyes.ball(pixels,eyeX,.004,-.005,.031,.064,.008,.71,[0,0,side*eyeTilt],true);
    eyes.ball(snow,eyeX-.005-.035*side*eyeTilt,.039,-.011,.017,.016,.005,.8,null,true);
    if(index===2) head.box(accent,.128*side,.055,-.355,.136,.019,.016,.006,[0,0,side*.31],true);
    for(let n=0;n<3;n++){
      head.box(index===2 ? 0xff6298 : accent,side*(.18+.018*n),-.084,-.348+.004*n,.011,.027,.013,.003,
        [0,-side*.28,-.38],true);
    }
    head.box(0x79a6c4,side*.22,.107,-.33,.049,.008,.013,.003,[.29,-side*.22,.09*side],true);
    head.box(0x86a1b0,side*.125,-.208,-.259,.052,.014,.018,.005,[.1,side*.27,.23*side]);
    // Headphone rings add visual separation between trim, cheek and ears.
    const across=[0,0,PI/2];
    head.drum(ink,side*.341,-.011,.021,.14,.096,.143,across);
    head.drum(shell,side*.383,-.011,.021,.116,.054,.115,across);
    head.drum(dark,side*.41,-.011,.021,.081,.028,.081,across);
    head.drum(ink,side*.42,-.011,.021,.058,.019,.058,across);
    head.drum(pixels,side*.43,-.011,.021,.037,.01,.037,across,true);
    head.box(ink,side*.289,.09,.222,.051,.142,.054,.013,[.1,side*.45,.1*side]);
    // Rear vent stripes curl toward each headphone.
    for(let k=0;k<3;k++)
      head.box(ink,side*(.196+k*.012),-.069+k*.044,.329-k*.004,.085,.021,.025,.008,
        [0,side*.388,side*.23]);

    const ear=new Part(head,'Aerial '+hand,side*(index===1 ? .15 : .225),.173,.026);
    ears.push(ear);
    if(index===0) {
      ear.form(paint,0,0,0,[
        [-.051,.119,.102,0,0,dark],[.067,.124,.112,0,.01],
        [.128,.102,.101,.028*side,.021],[.244,.052,.057,.068*side,.052],
        [.305,.024,.032,.099*side,.065,suit],[.314,.011,.016,.102*side,.069,ink]
      ],.65);
      ear.form(ink,0,0,0,[[.047,.093,.031,0,-.091],[.086,.103,.04,0,-.083],
        [.211,.048,.031,.062*side,-.019],[.287,.009,.018,.098*side,.034]],.72);
      ear.form(inset,0,0,0,[[.09,.063,.015,.012*side,-.116],
        [.113,.067,.018,.022*side,-.108],[.227,.007,.011,.073*side,-.022]],.67);
      ear.box(shell,side*.053,.18,.113,.128,.042,.045,.011,[.05,0,side*.31]);
    } else if(index===1) {
      ear.form(dark,0,0,0,[[0,.053,.054],[.126,.075,.084],[.309,.07,.059,0,.019,paint],
        [.386,.062,.05,0,.028,paint],[.423,.031,.033,0,.035,shell],[.431,.005,.007,0,.036,shell]],.6);
      for(const f of [-1,1]) ear.box(f<0 ? ink : shell,0,.239,f*.071+.013,.092,.287,.028,.01,
        [.121-f*.037,0,0]);
      ear.box(pixels,0,.245,-.076,.044,.187,.018,.01,[.152,0,0],true);
      ear.box(dark,0,.298,.105,.072,.033,.023,.011);
    } else {
      ear.form(dark,0,0,0,[
        [-.121,.143,.122],[-.006,.144,.139,.068*side,.015],
        [.078,.108,.124,.106*side,.052,paint],[.155,.073,.085,.147*side,.095,paint],
        [.224,.052,.055,.164*side,.099,accent],[.295,.011,.013,.161*side,.061,accent]
      ],.72);
      ear.box(ink,.108*side,.083,-.065,.093,.031,.047,.012,[.12,0,side*-.43]);
      ear.drum(accent,.053*side,.003,.023,.122,.044,.122,[0,0,-side*.48]);
    }
  }
  // The team emblem is visible in chase view too.
  head.drum(ink,0,.027,.348,.119,.027,.116,[PI/2,0,0]);
  head.drum(dark,0,.027,.362,.102,.014,.103,[PI/2,0,0]);
  if(index===0){
    for(let i=-1;i<=1;i+=2)
      head.box(shell,i*.018,.027-i*.027,.373,.04,.088,.011,.005,[0,0,-.5],true);
  } else if(index===1) {
    for(const i of [-1,1])
      head.box(pixels,i*.032,.027,.373,.029,.123,.012,.005,[0,0,-.31],true);
  } else {
    head.box(accent,0,.027,.373,.1,.1,.011,.005,[0,0,PI/4],true);
    head.box(dark,0,.027,.381,.05,.05,.011,.005,[0,0,PI/4],true);
  }
  return {head, eyes, ears};
}

function makeBody(root,index,palette) {
  const [paint,dark,cloth,accent,pixels]=palette;
  const hips=new Part(root,'Drive belt');
  hips.ball(suit,0,.007,0,.195,.117,.141,.74);
  hips.drum(ink,0,.043,0,.21,.081,.153);
  hips.box(silver,0,.046,-.148,.114,.076,.031);
  hips.box(ink,0,.047,-.165,.067,.053,.014);
  const body=new Part(hips,'Jacket',0,.08);
  body.form(shell,0,0,0,[
    [-.022,.16,.129,0,0,suit],[.023,.178,.133,0,0,ink],
    [.045,.178,.139,0,0,dark],[.127,.191,.153],
    [.163,.211,.163,0,0,paint],[.229,.244,.152,0,0,paint],
    [.263,.191,.131,0,0,dark],[.293,.137,.119,0,0,suit]
  ]);
  body.box(ink,0,.171,-.164,.083,.081,.038,.012,[0,0,PI/4]);
  body.box(accent,0,.171,-.185,.046,.046,.014,.006,[0,0,PI/4],true);
  body.box(ink,0,.131,.153,.309,.314,.133,.038);
  body.box(dark,0,.142,.198,.264,.268,.115,.026);
  body.box(shell,0,.186,.24,.21,.137,.071,.024);
  body.box(suit,0,.196,.274,.14,.083,.022);
  for(let i=-1;i<=1;i++)
    body.box(pixels,i*.039,.196,.287,.024,.043,.012,.004,[0,0,-.26],true);
  for(const side of [-1,1]){
    body.box(paint,side*.189,.025,-.016,.073,.103,.167,.017,[0,0,-side*.23]);
    body.box(ink,side*.117,.183,-.136,.043,.173,.041,.011,[.11,0,-side*.38]);
    body.box(silver,side*.111,.157,-.162,.057,.037,.026,.006,[.11,0,-side*.38]);
    body.box(paint,side*.127,.132,.214,.087,.213,.113);
    body.drum(ink,side*.085,.048,.205,.065,.102);
    body.drum(alloy,side*.085,.011,.205,.066,.042);
    body.drum(pixels,side*.085,.005,.205,.067,.019,.067,null,true);
  }
  // Knotted collar and two independently waving folds of cloth.
  body.form(cloth,0,.294,0,[
    [-.059,.172,.156],[-.025,.212,.176],[.031,.207,.19],[.056,.135,.123]
  ],.86,18,[-.01,0,-.105]);
  body.drum(cloth,0,.292,-.025,.21,.063,.189,[-.12,0,.115]);
  body.ball(cloth,-.163,.295,.131,.098,.079,.081,.81);
  const scarf=new Part(body,'Scarf',-.164,.285,.169);
  scarf.form(cloth,0,0,0,[
    [-.03,.049,.036],[.138,.066,.024],[.32,.079,.021]
  ],.45,10,[PI/2,0,0]);
  const tail=new Part(scarf,'Flying hem',0,0,.30);
  tail.form(cloth,0,0,0,[
    [0,.078,.021],[.146,.082,.021],[.175,.081,.021,0,0,shell],
    [.213,.082,.02,0,0,shell],[.221,.081,.019],[.275,.082,.017]
  ],.42,10,[PI/2,0,0]);
  for(const i of [-1,1])
    tail.form(cloth,.041*i,0,.27,[[0,.041,.017],[.101,.005,.013,.033*i]],.45,8,[PI/2,0,0]);
  if(index===2) body.scale.x=1.055;
  return {hips,body,scarf,tail};
}

function makeLimbs({hips,body},side,index,palette) {
  const [paint,dark,,accent,pixels]=palette;
  const id=side===1 ? ' L' : ' R';
  const arm=new Part(body,'Shoulder'+id,side*.245,.217,.002);
  arm.ball(suit,0,-.087,0,.073,.148,.077,.84);
  arm.ball(paint,side*.013,-.021,0,.096,.102,.104,.76);
  arm.drum(dark,side*.05,-.066,0,.081,.049,.091,[0,0,side*.26]);
  arm.drum(ink,side*.094,-.012,0,.062,.051,.059,[0,0,PI/2]);
  arm.drum(accent,side*.121,-.012,0,.033,.012,.034,[0,0,PI/2]);
  if(index===2) {
    arm.form(dark,0,0,0,[
      [-.09,.122,.124,.016*side],[-.063,.137,.13,.022*side],
      [.018,.14,.127,.021*side,0,paint],[.064,.103,.094]
    ],.43,12);
    arm.box(accent,.041*side,-.019,-.129,.082,.035,.019,.006,[0,0,-.45*side]);
    arm.drum(ink,.158*side,-.023,0,.078,.021,.082,[0,0,PI/2]);
    arm.drum(accent,.171*side,-.023,0,.043,.022,.048,[0,0,PI/2]);
  }
  const hand=new Part(arm,'Gauntlet'+id,0,-.208,0);
  hand.ball(rubber,0,0,0,.073,.073,.073);
  hand.form(index===2 ? dark : shell,0,0,0,[[-.206,.088,.097,0,0,ink],
    [-.161,.091,.094],[-.064,.078,.081],[-.045,.058,.071,0,0,silver]]);
  hand.box(paint,0,-.166,0,.207,.07,.219,.023);
  hand.box(ink,0,-.194,0,.214,.024,.225,.008);
  hand.box(ink,side*.082,-.107,0,.028,.071,.045,.012);
  hand.box(pixels,side*.097,-.107,0,.013,.047,.019,.004,null,true);
  hand.ball(ink,0,-.255,0,.092,.092,.095,.76);
  hand.box(paint,.074*side,-.259,0,.058,.089,.133,.021);
  for(let j=-1;j<=1;j++)
    hand.box(suit,-.017*side,-.291,.049*j,.106,.106,.043,.019);
  hand.ball(suit,-.059*side,-.24,-.057,.057,.049,.055,.73);
  if(index===2) {
    hand.scale.set(1.19,1.055,1.2);
    hand.box(accent,side*.104,-.255,-.003,.015,.044,.044,.005,[PI/4,0,0]);
  }
  const thigh=new Part(hips,'Thigh'+id,side*.118,0);
  thigh.ball(suit,0,-.119,0,.094,.18,.101,.78);
  thigh.drum(ink,0,-.145,0,.096,.065,.108);
  thigh.drum(dark,0,-.132,0,.099,.031,.11);
  thigh.box(paint,side*.077,-.118,.024,.064,.107,.139,.021);
  const shin=new Part(thigh,'Knee'+id,0,-.28);
  shin.ball(ink,0,0,0,.087,.086,.088);
  shin.box(dark,0,-.026,-.058,.152,.133,.087,.037);
  shin.form(shell,0,0,0,[[-.237,.072,.079,0,0,suit],
    [-.186,.084,.092],[-.112,.096,.096],[-.059,.081,.079,0,0,silver]]);
  shin.box(paint,0,-.102,0,.214,.059,.233,.019);
  shin.box(ink,0,-.133,0,.211,.022,.217,.008);
  const shoe=new Part(shin,'Hi-top'+id,0,-.25);
  shoe.box(rubber,0,-.131,-.046,.216,.041,.373,.017);
  shoe.box(shell,0,-.098,-.046,.227,.047,.377,.017);
  shoe.form(paint,0,0,0,[
    [-.09,.108,.182,0,-.048,dark],[-.049,.111,.186,0,-.045],
    [-.012,.107,.169,0,-.034],[.006,.103,.132,0,-.013],
    [.051,.105,.112],[.074,.104,.105,0,0,dark],[.081,.083,.086,0,0,suit]
  ],.54,16);
  shoe.box(ink,0,-.013,-.137,.116,.047,.127,.016,[-.48,0,0]);
  for(let n=0;n<2;n++)
    shoe.box(shell,0,-.001+n*.028,-.185+n*.041,.129,.016,.026,.006,[-.48,0,0]);
  shoe.box(dark,0,-.035,.12,.16,.111,.049,.017);
  shoe.box(pixels,0,-.037,.145,.105,.026,.015,.006,null,true);
  shoe.box(ink,0,.031,.109,.049,.108,.027);
  for (const s of [-1,1])
    shoe.box(shell,s*.109,-.043,-.025,.019,.042,.143,.007,[-.33,0,0]);
  for(let n=0;n<4;n++)
    shoe.box(alloy,0,-.151,-.173+n*.078,.139,.006,.019,.002);
  return {side,arm,hand,thigh,shin,shoe};
}

// Two-link leg solver. Targets are relative to the hip and point along -Z.
// Locking the shoe angle separately keeps its sole level through foot strike.
function legPose(limb,down,z,pitch,splay) {
  const {hip,knee}=solveHinge(.28,.25,down,z,limb);
  limb.thigh.rotation.set(hip,0,splay,'ZXY');
  limb.shin.rotation.x=knee;
  limb.shoe.rotation.set(pitch-hip-knee,-.111*limb.side,-splay);
}

// The scene owns root translation and yaw, including the jump arc. Supply
// elapsed seconds and metres/second to pose(), then the current mode, height
// in metres, slide progress [0,1] and signed lane change [-1,1].
export function createRunner(index=0) {
  if(!Number.isInteger(index)||index<0||index>=palettes.length)index=0;
  const palette=palettes[index];
  const root=new Node();
  root.name=['Kite','Echo','Nova'][index];
  const torso=makeBody(root,index,palette);
  const {hips,body,scarf,tail}=torso;
  const {head,ears,eyes}=makeHelmet(body,index,palette);
  const limbs=[-1,1].map(side=>makeLimbs(torso,side,index,palette));
  const mats=[{roughness:.47,metallic:.06},{unlit:true}];
  root.traverse(node=>{if(node instanceof Part)node.finish(mats)});
  let last=0,phase=0;

  function pose(time,speed,mode,jump=0,slide=0,lean=0) {
    const idle=mode==='menu', crash=mode==='crash';
    const strideHz=1.78+.049*min(speed,32);
    phase=(phase+min(.09,max(0,time-last))*TAU*strideHz)%TAU;
    last=time;
    // Gate checks begin at slide=.46. Get the head below the bar by
    // that point and let the runner settle during the remaining travel.
    const low=idle||crash ? 0 : clamp(min(2.09*slide,.93+.07*slide));
    const launch=idle||crash ? 0 : clamp(jump*1.64)*(1-low);
    const free=1-max(launch,low);
    const stride=sin(phase),reach=cos(phase);
    const breath=sin(2.57*time+1.7*index);
    const bob=idle ? .011*breath-.014*index : .062*stride*stride;
    hips.position.y=crash ? .199 : idle ? .652+bob : mix(.568+bob,.208,low);
    const pitch=crash ? -.53 : idle ? -.059+.024*breath : mix(-.268+.056*stride*reach-.102*launch,1.30,low);
    body.rotation.set(pitch,idle ? .17-.03*breath : .166*reach*free,
      crash ? -.103 : idle ? .057 : (-.27*lean+.062*stride)*free,'ZXY');
    head.rotation.set(crash ? .156 : idle ? .106+.031*breath : .19-.80*low+.047*reach*stride*free,
      idle ? -.24+.14*sin(.9*time) : .28*lean-.135*reach*free,
      crash ? .111 : idle ? -.103+.056*sin(2*time) : -.052*stride*free);
    const blink=(time+.71*index)%4.3;
    eyes.scale.y=crash ? .111 : 1-.88*max(0,1-abs(blink-3.2)*13);
    for(let i=0;i<2;i++) {
      const s=limbs[i].side;
      const spring=idle ? .067*sin(3*time+i)+.112*(index===1)*sin(5.3*time+2*i) : .087*reach*s*free;
      ears[i].rotation.set((idle ? .006 : .19)+spring+.25*launch+.211*low,0,
        -s*(index===1 ? .227 : .043)+spring*.4);
    }
    scarf.rotation.set(crash ? .45 : idle ? .48+.112*breath : mix(.145+.094*stride,-1.52,low),
      idle ? -.854 : -.524+.147*sin(time*4)-.491*low,.103+.26*sin(8*time));
    tail.rotation.set(.258*sin(12*time)+.12, .226*cos(9*time), .23*sin(11*time));

    for(const limb of limbs) {
      const s=limb.side;
      const swing=s*reach, recoil=max(0,-s*stride);
      const lift=.318*recoil*recoil;
      let arm=-.77*swing-.36, elbow=1.05+.244*abs(swing);
      let out=.207+.087*abs(stride);
      let down=hips.position.y-.154-lift;
      let z=-.346*swing+.135*recoil;
      let angle=.246*swing-.67*recoil;
      let spread=.054;
      if(idle) {
        down=hips.position.y-(index===2 ? .146 : .151);
        z=-s*.095;
        angle=0;
        spread=.131;
        arm=s===1 ? -.415+.056*breath : -.197;
        elbow=s===1 ? .337 : 1.16;
        out=s===1 ? .236 : .47+.02*breath;
        if(index===1&&s===1) {
          // Echo raises a fist in greeting.
          out=1.49+.052*breath;
          arm=.22;
          elbow=.51;
        } else if(index===2) {
          // Nova's staggered guard and broader stance.
          arm=.155+.11*s;
          elbow=1.32-.074*s*breath;
          out=.362+.062*s;
          spread=.208;
        }
      } else if(crash) {
        down=-.003;
        z=-.459+s*.045;
        spread=.204;
        angle=.78;
        arm=-.70;
        elbow=.45;
        out=.56;
      } else {
        down=mix(down,s===1 ? .117 : .203,launch);
        z=mix(z,s===1 ? -.197 : .241,launch);
        angle=mix(angle,s===1 ? -.14 : -.974,launch);
        arm=mix(arm,s===1 ? -.84 : 1.39,launch);
        elbow=mix(elbow,.61,launch);
        out=mix(out,.92,launch);
        down+=lift*low;
        z=mix(z,-.497+s*.029,low);
        angle=mix(angle,.76,low);
        arm=mix(arm,-2.633,low);
        elbow=mix(elbow,.08,low);
        out=mix(out,.821,low);
      }
      // Rock from heel to toe around the shoe's contact point.
      if(!crash&&!idle) down-=(.154*(cos(angle)-1)+(angle<0 ? -.223 : .133)*sin(angle))*(1-launch);
      legPose(limb,down,z,angle,s*spread);
      limb.arm.rotation.set(arm,0,s*out,'ZXY');
      let curl=.055;
      if(idle) {
        if(index===2) curl=-.62;
        else if(s===-1) curl=-.753;
        else if(index===1) curl=1.04+.29*sin(time*6);
      }
      limb.hand.rotation.set(elbow,-s*.049,s*curl);
    }
  }
  pose(0,0,'menu');
  return {root,pose};
}
