#include "scenery.h"
#include "graphics/mesh.h"
#include <math.h>
#include <string.h>

typedef struct {
    GLint basis, eye, resolution;
    GLint starRadius, radius, kind, landing, biome, bodies, seconds, cloudCover, center, phase;
} SkyLocs;

static Geometry geometry[3];
static GLuint bodies, deep, lines, traffic, trafficVAO, trafficBuffer;
static SkyLocs deep_loc, lines_loc, bodies_loc, traffic_loc;
static size_t traffic_cap = 0;
static GLsizei resident_traffic_instances = 0;

static void cache_sky(GLuint id, SkyLocs *l) {
    l->basis = glGetUniformLocation(id, "basis");
    l->eye = glGetUniformLocation(id, "eye");
    l->resolution = glGetUniformLocation(id, "resolution");
    l->starRadius = glGetUniformLocation(id, "starRadius");
    l->radius = glGetUniformLocation(id, "radius");
    l->kind = glGetUniformLocation(id, "kind");
    l->landing = glGetUniformLocation(id, "landing");
    l->biome = glGetUniformLocation(id, "biome");
    l->bodies = glGetUniformLocation(id, "bodies");
    l->seconds = glGetUniformLocation(id, "seconds");
    l->cloudCover = glGetUniformLocation(id, "cloudCover");
    l->center = glGetUniformLocation(id, "center");
    l->phase = glGetUniformLocation(id, "phase");
}

void sky_close(void) {
    memset(geometry, 0, sizeof(geometry));
    bodies = deep = lines = traffic = trafficVAO = trafficBuffer = 0;
    traffic_cap = 0;
    resident_traffic_instances = 0;
}

int px_mesh(int index,const float *v,size_t nv,const unsigned *tri,size_t nt) {
    if(index<0 || index>2) return -1;
    return geometry_upload(&geometry[index],v,nv,tri,nt)?0:-1;
}

int sky_init(GLuint (*build)(const char *,const char *)) {
    bodies=build("planet.vert","planet.frag");
    deep=build("screen.vert","cosmos.frag");
    lines=build("path.vert","path.frag");
    traffic=build("traffic.vert","traffic.frag");
    if (!bodies || !deep || !lines || !traffic) return -1;
    cache_sky(deep, &deep_loc);
    cache_sky(lines, &lines_loc);
    cache_sky(bodies, &bodies_loc);
    cache_sky(traffic, &traffic_loc);
    glGenVertexArrays(1,&trafficVAO);
    glGenBuffers(1,&trafficBuffer);
    glBindVertexArray(trafficVAO);
    glBindBuffer(GL_ARRAY_BUFFER,trafficBuffer);
    for (GLuint i=0;i<2;i++) {
        glVertexAttribPointer(i,4,GL_FLOAT,GL_FALSE,8*sizeof(float),i?(void*)(4*sizeof(float)):NULL);
        glEnableVertexAttribArray(i);
        glVertexAttribDivisor(i,1);
    }
    glBindVertexArray(0);
    return 0;
}

static void camera(GLuint id,const SkyLocs *l,const float *data,int w,int h) {
    glUseProgram(id);
    if (l->basis >= 0) glUniformMatrix3fv(l->basis,1,GL_FALSE,data);
    if (l->eye >= 0) glUniform3fv(l->eye,1,data+9);
    if (l->resolution >= 0) glUniform2f(l->resolution,(float)w,(float)h);
}

static void body(int kind,const float *position,float yaw,float tilt,float scale) {
    float s=sinf(yaw),c=cosf(yaw),a=sinf(tilt),b=cosf(tilt);
    float r=position[3]*scale;
    float model[]={ c*b*r,c*a*r,s*r,0, -a*r,b*r,0,0, -s*b*r,-s*a*r,c*r,0,
                    position[0],position[1],position[2],1 };
    glUniform1i(bodies_loc.kind,kind);
    geometry_draw(&geometry[kind==6?1:0],model,1);
}

// frame = camera basis, eye, six [center.xyz,radius] records, time, cloud cover.
int sky_draw(GLuint galaxy, GLuint fullscreen,const float *frame,size_t n,
             const float *ships,size_t ns,const float *lights,size_t nl,int w,int h,int view,int wire,int biome,int reuse_traffic) {
    if(n!=38 || ns%16 || ns>16*128 || nl%8 || nl>8*32768) return -1;
    const float *pos=frame+12;
    float t=frame[36];
    camera(deep,&deep_loc,frame,w,h);
    glBindVertexArray(fullscreen);
    glBindTexture(GL_TEXTURE_2D,galaxy);
    glUniform1f(deep_loc.starRadius,pos[3]);
    glDrawArrays(GL_TRIANGLES,0,3);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LESS);
    glClear(GL_DEPTH_BUFFER_BIT);
    if (view==1) {
        camera(lines,&lines_loc,frame,w,h);
        glEnable(GL_BLEND);
        glDepthMask(GL_FALSE);
        glBlendFunc(GL_SRC_ALPHA,GL_ONE_MINUS_SRC_ALPHA);
        for(int i=1;i<=5;i++) {
            if(i==3) continue;
            glUniform1f(lines_loc.radius,hypotf(pos[i*4],pos[i*4+2]));
            glDrawArrays(GL_LINE_LOOP,0,512);
        }
        glDepthMask(GL_TRUE);
        glDisable(GL_BLEND);
    }
    camera(bodies,&bodies_loc,frame,w,h);
    glUniform1i(bodies_loc.landing,view==8);
    glUniform1i(bodies_loc.biome,biome);
    glUniform4fv(bodies_loc.bodies,6,pos);
    glUniform1f(bodies_loc.seconds,t);
    glUniform1f(bodies_loc.cloudCover,frame[37]);
    glEnable(GL_CULL_FACE);
    if(wire) glPolygonMode(GL_FRONT_AND_BACK,GL_LINE);
    for(int i=0;i<6;i++) body(i,pos+4*i,t*(.017f+.006f*i),i==4?.33f:.15f,1);
    glDisable(GL_CULL_FACE);
    glUniform1i(bodies_loc.kind,7);
    geometry_draw(&geometry[2],ships,(int)(ns/16));
    glPolygonMode(GL_FRONT_AND_BACK,GL_FILL);
    if (!wire) {
        glEnable(GL_BLEND);
        glDepthMask(GL_FALSE);
        glBlendFunc(GL_SRC_ALPHA,GL_ONE_MINUS_SRC_ALPHA);
        body(6,pos+16,0,.33f,1);
        glEnable(GL_CULL_FACE);
        glBlendFunc(GL_ONE,GL_ONE);
        body(8,pos+8,0,0,1.029f);
        glDisable(GL_CULL_FACE);
        glDepthMask(GL_TRUE);
        glDisable(GL_BLEND);
    }
    GLsizei traffic_count = nl ? (GLsizei)(nl/8) : (reuse_traffic ? resident_traffic_instances : 0);
    if(traffic_count > 0) {
        camera(traffic,&traffic_loc,frame,w,h);
        glUniform3fv(traffic_loc.center,1,pos+8);
        glUniform1f(traffic_loc.phase,fmodf(t,1.f/30.f));
        glBindVertexArray(trafficVAO);
        if(nl) {
            glBindBuffer(GL_ARRAY_BUFFER,trafficBuffer);
            if(nl > traffic_cap) {
                glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)(nl*sizeof(float)),lights,GL_DYNAMIC_DRAW);
                traffic_cap = nl;
            } else {
                glBufferSubData(GL_ARRAY_BUFFER,0,(GLsizeiptr)(nl*sizeof(float)),lights);
            }
            resident_traffic_instances = traffic_count;
        }
        glEnable(GL_BLEND);
        glBlendFunc(GL_ONE,GL_ONE);
        glDepthMask(GL_FALSE);
        glDrawArraysInstanced(GL_TRIANGLES,0,6,traffic_count);
        glDepthMask(GL_TRUE);
        glDisable(GL_BLEND);
    }
    glDisable(GL_DEPTH_TEST);
    return 0;
}
