// The words of the menus, in the order of play/menu_words.blood. A game keeps
// its own ones in its texts from 100 on, each beside its translation.
export const WORDS='start continue new_game start_over quit paused resume restart restart_level main_menu next_level play_again level time_left next sound_on sound_off music effects voices ambience score elapsed time total collected defeated best best_time new_best new_best_time win wins controls move look jump dash attack pause sound forward back left right press_key standard_keys done captions on off heard_hit heard_defeat heard_switch heard_shot heard_door heard_checkpoint heard_key heard_power heard_spawn heard_push heard_thunder how_to_play try_again ask_again use shield haste gate_open gate_closed'.split(' ');
// English for the captions. The menus of the page bring their own.
export const DEFAULTS={heard_hit:'You are hit',heard_defeat:'Enemy beaten',heard_switch:'Switch',heard_shot:'Shot',heard_door:'Door opens',heard_checkpoint:'Checkpoint',heard_key:'Key taken',heard_power:'Power taken',heard_spawn:'Enemy appears',heard_push:'Something is pushed',heard_thunder:'Thunder'};
const MENU=100;
// The level's own word, then the one of level 1, then nothing.
export function ownWord(level,first,name,alternate){
  const i=MENU+2*WORDS.indexOf(name);
  for(const texts of [level,first]){
    const word=(alternate&&texts?.[i+1]?.trim())||texts?.[i]?.trim();
    if(word)return word;
  }
  return '';
}
// Put values where the word has #, in turn.
export function filled(word,...values){
  if(!word.includes('#'))return [word,...values].join(' ');
  return word.replace(/#/g,m=>values.length?values.shift():'');
}
