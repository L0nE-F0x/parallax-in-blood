// Hand one shader file to the compiler. A line `#include look.glsl a b` brings
// in the text the browser draws games with too: its first part, then the parts
// named `//# a` and `//# b`. So both players share one look. The classic look
// leaves the cinematic lines out while compiling, and stays exactly as it was.
#pragma once
static bool look_source(GLuint id,const char *source) {
    static const char mark[]="#include look.glsl";
    const char *at=strstr(source,mark),*base=SDL_GetBasePath();
    static const char breeze[]="#include wind.glsl";
    const char *blows=strstr(source,breeze);
    if(blows) {
        char where[4096],*whole=NULL;
        if(!base || snprintf(where,sizeof where,"%s../shaders/wind.glsl",base)>=(int)sizeof where) return false;
        char *wind=SDL_LoadFile(where,NULL);
        if(!wind) return false;
        // A wind that names itself would never end.
        bool ok=!strstr(wind,breeze) && SDL_asprintf(&whole,"%.*s%s%s",(int)(blows-source),source,wind,blows+sizeof breeze-1)>=0 && look_source(id,whole);
        SDL_free(whole);
        SDL_free(wind);
        return ok;
    }
    if(!at) { glShaderSource(id,1,&source,NULL); return true; }
    char path[4096];
    if(!base || snprintf(path,sizeof path,"%s../shaders/look.glsl",base)>=(int)sizeof path) return false;
    char *text=SDL_LoadFile(path,NULL);
    const char *end=text?strchr(at,'\n'):NULL,*first=text?strstr(text,"\n//# "):NULL;
    if(!end || !first) { SDL_free(text); return false; }
    enum { PARTS=20 };
    const char *parts[PARTS]={source,look_classic()?"#define CLASSIC\n":"",look_soils()?"#define SOILS\n":"",text};
    GLint sizes[PARTS]={(GLint)(at-source),-1,-1,(GLint)(first+1-text)};
    int n=4;
    for(const char *p=at+sizeof mark-1;p<end;) {
        while(*p==' ') p++;
        size_t len=strcspn(p," \n");
        char head[40];
        const char *part=len && len<32 && n<PARTS-1 && snprintf(head,sizeof head,"\n//# %.*s\n",(int)len,p)>0?strstr(text,head):NULL;
        if(!part) { SDL_free(text); return false; }
        const char *next=strstr(part+1,"\n//# ");
        parts[n]=part+1;
        sizes[n++]=next?(GLint)(next-part):-1;
        p+=len;
    }
    parts[n]=end;
    sizes[n++]=-1;
    glShaderSource(id,n,parts,sizes);
    SDL_free(text);
    return true;
}
