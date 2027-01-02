#version 410 core
// Premultiplied output. Light adds, shards and smoke cover.
in vec2 at;
flat in vec4 ink;
flat in int kind;
flat in vec3 anchor;
out vec4 color;
uniform vec4 look[24];
#include look.glsl gate streak
void main() {
    if(kind==10 || kind==11) {
        vec4 badge=gateMark(at,kind==11);
        if(kind==11)badge.a*=lockVisibility(anchor);
        color=vec4(badge.rgb*badge.a,badge.a);
        return;
    }
    float r=length(at),width=max(.045,1.6*fwidth(r)),m;
    if(kind==13) {
        // Match the two browser layers in one row. Keep the middle clear
        // enough to see the player even when a shot crosses the rim.
        float d=r*(1.15/.82);
        float rim=1.-smoothstep(0.,clamp(width*(1.15/.82),.10,.19),abs(d-.86));
        rim+=.16*smoothstep(.2,.86,d)*step(d,.86);
        m=rim*ink.a+.2*pow(max(0.,1.-r),2.2);
        color=vec4(ink.rgb*m,0.);
        return;
    }
    if(kind==14) {
        color=vec4(ink.rgb*ink.a*pow(max(0.,1.-r),2.2),0.);
        return;
    }
    if(kind==1) {
        m=1.-smoothstep(.86,1.,max(abs(at.x),abs(at.y)));
        color=vec4(ink.rgb*(.72+.28*at.y),1.)*m*ink.a;
        return;
    }
    if(kind==6) {
        m=(1.-smoothstep(.66,1.,r))*ink.a;
        color=vec4(ink.rgb*m,m);
        return;
    }
    if(kind==5) {
        m=(1.-smoothstep(.15,1.,r))*ink.a;
        color=vec4(ink.rgb*m,m);
        return;
    }
    if(kind==12) {
        vec4 sparkInk=amberStreak(at,ink.rgb);
        m=sparkInk.a*ink.a;
        color=vec4(sparkInk.rgb*m,m);
        return;
    } else if(kind==7) {
        // Tiny rings can be a fraction of a pixel wide. A raw derivative
        // can exceed their radius, revealing the edges of the quad.
        float radial=1.-smoothstep(0.,min(.49,width),abs(r-.69));
        m=radial*(1.-smoothstep(.79,.98,r));
    } else if(kind==2) {
        m=1.-smoothstep(0.,width,abs(r-.90));
        m+=.24*smoothstep(.35,.9,r)*(1.-smoothstep(.9,1.,r));
    } else if(kind==4) {
        m=exp(-5.*at.x*at.x)*pow(max(0.,.5-.5*at.y),1.6)*(1.-smoothstep(.75,1.,abs(at.x)));
    } else {
        m=pow(max(0.,1.-r),2.);
        if(kind==0) m+=1.6*pow(max(0.,1.-1.9*r),3.);
    }
    color=vec4(ink.rgb*m*ink.a,0.);
}
