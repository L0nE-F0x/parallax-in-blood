// Where the player stands among the sounds: side, distance, walls, and the
// weather for the beds of the scene. play_ears.blood does the same on the desktop.
const AGAIN=6,WATER=12; // ticks between two looks at the walls, and at the water

export class Ears{
  // `side(x,y,z)` gives {pan,metres}.
  constructor(game,side){this.game=game;this.side=side;this.clear();}
  // Another level or run.
  clear(){this.room=this.game.room;this.known=new Map();this.water=null;}
  // `key` is a sound that stays: its walls are looked at now and then.
  spot(x,y,z,key){
    const at=this.side(x,y,z),share=this.room[2]/100,tick=this.game.tick;
    if(!(share>0))return {...at,dull:0};
    let k=key===undefined?null:this.known.get(key);
    if(!k||tick<k.tick||tick-k.tick>=AGAIN){
      k={tick,dull:this.game.behind(x,y,z)*share};
      if(key!==undefined){if(this.known.size>64)this.known.clear();this.known.set(key,k);}
    }
    return {...at,dull:k.dull};
  }
  // Wind, rain, insects and water, 0 to 1, then the side of the water.
  airs(looks){
    const {room,game}=this;
    if(!(room[3]||room[4]||room[5]||room[6]))return null;
    const [wind,rain,insects]=game.airs(room,looks[59],looks[15],looks[27],game.tick/120);
    if(room[5]&&(!this.water||game.tick<this.water.tick||game.tick-this.water.tick>=WATER))this.water={tick:game.tick,at:game.brook()};
    const [x,y,z,loud]=this.water?.at??[0,0,0,0];
    return [wind,rain,insects,loud*room[5]/100,loud>0?this.side(x,y,z).pan:0];
  }
}
