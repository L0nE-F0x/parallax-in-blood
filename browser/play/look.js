// Names for the light of a game. play/look.blood owns the numbers, and the
// stage hands them to shaders/look.glsl unchanged.
export const MEADOW=2,COURT=3,WATER=4,NONE=5;

export function look(rows,settings){
  const three=row=>Array.from(rows.subarray(row*4,row*4+3));
  return {rows,dir:three(1),accent:three(7),soil:three(8),night:rows[15],air:rows.subarray(48,56),style:settings.ground_style};
}
