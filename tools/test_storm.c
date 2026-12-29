#include <math.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
typedef unsigned int GLuint;
typedef int GLint;
typedef uint32_t Uint32;
enum { GL_TEXTURE12, GL_TEXTURE_3D, GL_TEXTURE_MIN_FILTER, GL_LINEAR, GL_TEXTURE_MAG_FILTER, GL_R8, GL_RED, GL_UNSIGNED_BYTE, GL_TEXTURE0, GL_NO_ERROR };
static struct { int quality; } app={2};
static int failed=0,deleted=0,gen=0;
static float volume=0,pulse=0,secs=0,intensity=0;
static GLint glGetUniformLocation(GLuint id,const char *name) {
    if(!id) return -1;
    if(!strcmp(name,"storm")) return 1;
    if(!strcmp(name,"hasStormNoise")) return 2;
    if(!strcmp(name,"stormPulse")) return 3;
    if(!strcmp(name,"stormTime")) return 4;
    return 5;
}
static void glUniform1i(GLint location, GLint v) { if(location==2) volume=v; }
static void glUniform1f(GLint location,float value) {
    if(location==1) intensity=value;
    if(location==3) pulse=value;
    if(location==4) secs=value;
}
static void glUniform4fv(GLint location,GLint n,const float *f) { assert(location==5 && n==1 && f!=NULL); }
static void glDeleteTextures(int n,GLuint *id) { assert(n==1 && *id); deleted++; }
static void glGenTextures(int n,GLuint *id) { assert(n==1); *id=++gen; }
static int glGetError(void) { return failed?77:GL_NO_ERROR; }
#define glTexImage3D(...)
#define glBindTexture(...)
#define glTexParameteri(...)
#define glActiveTexture(...)
#define glUseProgram(...)
#include "../graphics/storm.h"
int main(void) {
    storm_link(0); assert(!storm_context.count);
    storm_link(2); storm_link(3); storm_link(2); assert(storm_context.count==2);
    storm_street((float[]){5,6,7,8}); assert(storm_context.street[3]==8);
    storm_street(NULL); assert(storm_context.street[3]==0);
    storm_street((float[]){5,6,NAN,8}); assert(storm_context.street[0]==0);
    storm_upload(0,2,0,1); assert(!gen);
    storm_upload(NAN,INFINITY,0,1); assert(!gen && secs==0 && intensity==0);
    failed=1; storm_upload(1,2,0,1);
    assert(gen==1 && deleted==1 && !volume && pulse==1);
    failed=0; storm_upload(1.5f,14,0,1); assert(gen==1 && pulse==1 && intensity==1);
    storm_upload(1,14,1,1); assert(pulse==0);
    storm_forget(2); assert(storm_context.count==1);
    storm_reset(); assert(storm_context.count==0 && deleted==1);
    storm_link(3);
    storm_upload(1,2,0,1); assert(gen==2 && deleted==1 && volume && pulse==1);
    storm_upload(-1,2,1,0); assert(intensity==0);
    storm_reset(); assert(deleted==2);
    app.quality=0; storm_link(2);
    storm_upload(1,2,0,1); assert(gen==2 && !volume);
    storm_reset(); puts("Storm lifecycle, pulse, fallback, bounds passed");
}
