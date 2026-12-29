// The large world beside a level: where its files come from, the rules that
// read them and the layer that draws them. WORLD.md, "Games in a large world".
import {loadRules,Rules} from '../regions/rules.js';
import {RegionLayer} from '../regions/layer.js';
import {GPURegionLayer} from '../regions/gpulayer.js';
import {WorldSource} from '../regions/source.js';

// `read` replaces fetch where there is no page, see tools/play_check.mjs.
export async function openWorld(manifest,{base,read,low=false}={}){
  const source=new WorldSource(base,manifest,12,read),sight=low?448:640,memory=(low?192:512)*1024;
  source.index=await source.bytes(manifest.index);
  const rules=new Rules(await loadRules(await source.bytes(manifest.rules)));
  rules.open(source.index,256,{sight,memory,least:low?1:0});
  source.bind(rules.rows);
  let picture=null;
  return {
    index:source.index,squares:null,
    region:row=>source.region(row),
    // Every square at once, for a recording, which has no time to wait.
    async whole(){this.squares=await Promise.all(rules.rows.map((_,row)=>source.region(row)));},
    async load(){
      if(manifest.ground)picture=await createImageBitmap(new Blob([await source.bytes(manifest.ground)],{type:'image/png'}),
        {premultiplyAlpha:'none',colorSpaceConversion:'none'});
    },
    show(gl){
      rules.restart();
      source.startModels(rules,new URL(manifest.rules,base).href);
      const Layer=gl.device?GPURegionLayer:RegionLayer;
      const layer=new Layer(gl,rules,source,{low,sight,memory});
      try{
        if(picture)layer.setGround(picture);
      }catch(error){layer.dispose();throw error;}
      return layer;
    }
  };
}
