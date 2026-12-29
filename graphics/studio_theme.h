// Application preferences belong to the local Studio, never to a project.
typedef struct {
    unsigned canvas,panel,tile,line,accent,selected,text,muted,warning,coral,blue,hover,disabled;
} StudioPalette;
// Split Sun. Ink and Proof share the same Signal fill with Carbon text.
// Use the brighter or darker red for small text on its own surface.
#define STUDIO_CARBON 0x0c0c0dffu
static unsigned primary_fill(bool over) { return over?0xff594cffu:0xff392bffu; }
static const StudioPalette charcoal={
    STUDIO_CARBON,0x18181aff,0x242426ff,0x39393cff,0xff594cff,0x49221fff,
    0xf5f5f3ff,0xa9a9adff,0xffc486ff,0xff958dff,0x90baffff,0x38383bff,0x838386ff
};
static const StudioPalette ivory={
    0xf5f5f3ff,0xe8e8e7ff,0xfafaf9ff,0xc3c3c4ff,0xbd2119ff,0xffdad6ff,
    STUDIO_CARBON,0x56565cff,0x844309ff,0xbd2119ff,0x1552abff,0xffe3dfff,0x818185ff
};
// Draw functions select a palette for groups of controls. The Proof header,
// outliner and status bar retain dark surfaces. No game HUD uses this palette.
static const StudioPalette *palette_ui=&charcoal;
static const StudioPalette *body_palette(void) { return s.proof?&ivory:&charcoal; }
static struct { bool loaded,light,override; } theme;
#ifndef _WIN32
#define THEME_FILE "studio-theme.txt"
static int preferences_dir(void) {
    const char *home=SDL_getenv("PARALLAX_HOME");
    if(!home || home[0]!='/' || !home[1]) return -1;
    int fd=open(home,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
    struct stat st;
    if(fd>=0 && (fstat(fd,&st) || !S_ISDIR(st.st_mode))) { close(fd); return -1; }
    return fd;
}
static bool stored_proof(void) {
    int dir=preferences_dir();
    if(dir<0) return false;
    int fd=openat(dir,THEME_FILE,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
    close(dir);
    if(fd<0) return false;
    char buf[7];
    struct stat st;
    bool light=!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size==6 &&
               read(fd,buf,sizeof buf)==6 && !memcmp(buf,"proof\n",6);
    close(fd);
    return light;
}
static bool store_theme(void) {
    int dir=preferences_dir();
    if(dir<0) return false;
    char name[96];
    SDL_snprintf(name,sizeof name,".studio-theme-%ld-%llu",(long)getpid(),(unsigned long long)SDL_GetTicksNS());
    int fd=openat(dir,name,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
    if(fd<0) { close(dir); return false; }
    const char *value=s.proof?"proof\n":"ink\n";
    ssize_t bytes=(ssize_t)strlen(value);
    bool ok=write(fd,value,(size_t)bytes)==bytes && !fsync(fd);
    if(close(fd)) ok=false;
    if(!ok || renameat(dir,name,dir,THEME_FILE)) {
        unlinkat(dir,name,0);
        ok=false;
    }
    close(dir);
    return ok;
}
#else
static bool stored_proof(void) { return false; }
static bool store_theme(void) { return false; }
#endif
static bool load_theme(void) {
    if(!theme.loaded) {
        const char *env=SDL_getenv("PARALLAX_THEME");
        theme.override=env && (!strcmp(env,"ink") || !strcmp(env,"proof"));
        theme.light=theme.override?!strcmp(env,"proof"):stored_proof();
        theme.loaded=true;
    }
    return theme.light;
}
