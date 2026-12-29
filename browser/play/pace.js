// Keep play smooth by trading pixels and detail. Each change is a trial: if a
// step down does not help, the frame rate was not limited by drawing, so the
// picture goes back to full quality instead of getting worse for nothing.
const steps=[[1,0],[.85,0],[.8,1],[.68,1],[.6,2],[.5,2]];
const WINDOW=40,SLOW=18.9,QUICK=17.6;

export class Pace{
  constructor(touch=false){
    this.touch=touch;this.level=0;this.sum=0;this.count=0;this.trial=false;this.before=0;this.reference=0;this.hold=1;this.good=0;this.patience=8;this.average=0;
  }
  get tier(){return Math.max(steps[this.level][1],this.touch?1:0);}
  // Physical pixels per CSS pixel, with a hard cap on the total.
  ratio(width,height,device){
    const cap=this.touch?1.35e6:3.7e6;
    return Math.min(device,this.touch?2.2:2,Math.sqrt(cap/Math.max(1,width*height)))*steps[this.level][0];
  }
  // Feed one frame interval in milliseconds. True asks for a resize.
  sample(ms){
    if(!(ms>0)||ms>250)return false;
    this.sum+=ms;
    if(++this.count<WINDOW)return false;
    const average=this.average=this.sum/this.count;this.sum=this.count=0;
    if(this.trial){
      this.trial=false;
      if(average>this.reference*.93){this.level=this.before;this.hold=30;return true;}
      this.hold=1;return false;
    }
    if(this.hold>0){this.hold--;return false;}
    if(average>SLOW&&this.level<steps.length-1){
      if(this.good<0)this.patience=Math.min(64,this.patience*2);
      this.before=this.level++;this.reference=average;this.trial=true;this.good=0;return true;
    }
    if(average<QUICK&&this.level>0){
      if(++this.good>=this.patience){this.good=-3;this.level--;this.hold=1;return true;}
    }else if(this.good>0)this.good=0;
    return false;
  }
  reset(){this.sum=this.count=0;}
}
