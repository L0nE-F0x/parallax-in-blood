// For every vertex stage that includes this file by name, on the desktop and in
// the browser. browser/play/wgsl.js has the same in WGSL.
// What bends in the wind: the plants of a meadow, and models with leaves. It
// blows along BLOWS, and its gusts cross the land, so a wood and its meadow
// move together. gale: seconds and strength, 1 is a light breeze.
const vec2 BLOWS=vec2(.857,.515);
float gust(vec2 p,vec2 gale){
  float a=dot(p,BLOWS);
  return gale.y*(.8+.35*sin(gale.x*.7-a*.09)+.25*sin(gale.x*1.3-a*.05+dot(p,vec2(-.03,.05))));
}
// How far the tip of a small plant moves that is 1 m tall.
vec2 bending(vec2 foot,vec2 gale){
  float a=foot.x*.6+foot.y*.4;
  return vec2(1.,.6)*(gust(foot,gale)*(.03+.10*sin(gale.x*1.9-a))+gale.y*.03*sin(gale.x*4.3-foot.x*2.));
}
// The same for a point q metres from the foot of a tree of this height. The
// whole leans more towards the top, branches swing the more the farther out they
// are, and at their ends the leaves tremble. A trunk only leans.
vec3 swaying(vec3 q,vec3 foot,float tall,vec2 gale){
  float high=clamp(q.y/tall,0.,1.5),own=foot.x*.7+foot.z*1.1,g=gust(foot.xz,gale);
  float lean=tall*high*high*g*(.012+.010*sin(gale.x*3./sqrt(tall+1.)+own));
  float reach=min(length(q.xz),.6*tall)*smoothstep(.03,.25,high);
  float branch=.035*reach*g*sin(gale.x*1.7+own+dot(q,vec3(5.,3.,4.))/tall);
  float leaf=min(.12*reach,.02)*g*sin(gale.x*6.5+own+dot(q,vec3(3.1,2.3,2.7)));
  return vec3(BLOWS.x*lean-.4*BLOWS.y*branch+.6*leaf,.8*branch+leaf,BLOWS.y*lean+.4*BLOWS.x*branch+.5*leaf);
}
