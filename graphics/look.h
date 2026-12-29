// Hand one shader file to the compiler. A line `#include look.glsl a b` brings
// in the text the browser draws games with too: its first part, then the parts
// named `//# a` and `//# b`. So both players share one look.
#pragma once
static bool look_source(GLuint id,const char *source) {
    static const char mark[]="#include look.glsl";
    const char *at=strstr(source,mark),*base=SDL_GetBasePath();
    if(!at) { glShaderSource(id,1,&source,NULL); return true; }
    char path[4096];
    if(!base || snprintf(path,sizeof path,"%s../shaders/look.glsl",base)>=(int)sizeof path) return false;
    char *text=SDL_LoadFile(path,NULL);
    const char *end=text?strchr(at,'\n'):NULL,*first=text?strstr(text,"\n//# "):NULL;
    if(!end || !first) { SDL_free(text); return false; }
    enum { PARTS=12 };
    const char *parts[PARTS]={source,text};
    GLint sizes[PARTS]={(GLint)(at-source),(GLint)(first+1-text)};
    int n=2;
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
