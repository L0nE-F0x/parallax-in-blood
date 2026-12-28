// Application preferences belong to the local Studio, never to a project.
typedef struct {
    unsigned canvas,panel,tile,line,accent,selected,text,muted,warning,coral,blue,hover,disabled;
} StudioPalette;
static const StudioPalette charcoal={
    0x0c0c0eff,0x151517ff,0x242427ff,0x39393dff,0xff5064ff,0x431923ff,
    0xf5f1ebff,0xbab8b7ff,0xffc486ff,0xff958dff,0x90baffff,0x37373cff,0x838386ff
};
static const StudioPalette ivory={
    0xefeae2ff,0xfffcf7ff,0xeee8e1ff,0xc9c0b8ff,0xb70e2cff,0xffd3d8ff,
    0x1a1616ff,0x605b58ff,0x844309ff,0xb61932ff,0x1552abff,0xffe0e1ff,0x88817cff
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
