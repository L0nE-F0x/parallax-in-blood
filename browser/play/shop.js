// The shop and the bag. While one is open the rules wait. It shows what
// play/offers.blood says, and a choice goes back into the rules as one tick.
// Desktop players do the same in play_shop.blood, with the same words.
export const READY=0,SHORT=1,TAKEN=2,FULL=3;
// The press that opened the shop must not buy from it as well.
const HOLD=170;

// "Sharp sword: cuts twice as deep" is a name and what it does.
export function offerLabel(text){
  const clean=(text??'').trim(),at=clean.indexOf(': ');
  return at<0?[clean,'']:[clean.slice(0,at).trim(),clean.slice(at+2).trim()];
}
// Name, what it does, price, and why it cannot be had.
export function offerWords(offer,text,goods){
  const [name,detail]=offerLabel(text),free=offer.slot<0;
  return [name||'Offer '+offer.number,detail,
    offer.state===TAKEN?free?'Chosen':'Sold':free?'Free':offer.price+' '+goods[offer.slot],
    offer.state===SHORT?'Need '+offer.missing+' more':offer.state===FULL?'No use now':''];
}

export class Shop{
  // `take` is told the number of an offer, `close` that the player is done.
  constructor(root,{take,close,tick,translate}){
    const part=name=>root.querySelector('#'+name);
    Object.assign(this,{root,take,close,tick,heading:part('trader'),purse:part('purse'),list:part('wares'),leave:part('leave'),opened:0,rows:[]});
    this.size=part('choiceSize');this.language=part('choiceLanguage');
    this.leave.addEventListener('click',()=>this.close());
    this.size.addEventListener('click',()=>{
      const large=root.classList.toggle('large');
      this.size.textContent=large?'A-':'A+';
      this.size.setAttribute('aria-pressed',String(large));
      this.restore(this.last);this.tick();
    });
    this.language.addEventListener('click',()=>{translate();this.restore(this.last);this.tick();});
    root.addEventListener('keydown',e=>{
      if(e.key!=='Tab')return;
      const first=this.rows[0]?.node??this.leave,last=this.language.hidden?this.size:this.language;
      if(e.shiftKey&&e.target===first){e.preventDefault();last.focus();}
      else if(!e.shiftKey&&e.target===last){e.preventDefault();first.focus();}
    });
  }
  open(offers,name){
    this.opened=performance.now();this.heading.textContent=name;this.purse.textContent='';
    this.rows=offers.map(offer=>{
      const node=document.createElement('button'),parts=['b','small','strong','em'].map(tag=>document.createElement(tag));
      node.className='ware';node.append(...parts);
      node.addEventListener('focus',()=>{this.last=offer.number;});
      node.addEventListener('pointerdown',()=>{this.last=offer.number;});
      node.addEventListener('click',()=>{
        if(performance.now()-this.opened<HOLD)return;
        const now=this.offers.find(o=>o.number===offer.number);
        if(now?.state===READY)this.take(now.number);else this.tick();
      });
      return {node,parts};
    });
    this.list.replaceChildren(...this.rows.map(r=>r.node));
    this.last=offers.find(o=>o.state===READY)?.number??offers[0]?.number;
    this.list.scrollTop=0;
  }
  // `purse` lists the goods at hand. Assistive technology hears what changed.
  show(offers,texts,goods,purse,page){
    if(page)this.heading.textContent=page.heading;
    this.leave.firstElementChild.textContent=page?.close??'Close';
    this.language.hidden=!page?.other;
    this.language.textContent=page?.other??'';
    this.offers=offers;
    offers.forEach((offer,i)=>{
      const {node,parts}=this.rows[i],words=offer.words??offerWords(offer,texts(offer.text),goods);
      words.forEach((w,k)=>{if(parts[k].textContent!==w)parts[k].textContent=w;});
      // Still reachable, so that the reason can be read.
      node.setAttribute('aria-disabled',String(offer.state!==READY));
    });
    if(this.purse.textContent!==purse)this.purse.textContent=purse;
  }
  cursor(){
    const active=document.activeElement;
    return [this.leave,this.size,this.language].includes(active)?active.id:this.last;
  }
  restore(key){
    const button=[this.leave,this.size,this.language].find(b=>b.id===key&&!b.hidden);
    const node=button??this.rows[this.offers.findIndex(o=>o.number===key)]?.node??this.first;
    node.focus({preventScroll:true});
    node.scrollIntoView?.({block:'nearest'});
  }
  get first(){return this.rows[this.offers.findIndex(o=>o.state===READY)]?.node??this.leave;}
}
