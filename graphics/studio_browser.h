// Only reviewed scene metadata crosses this boundary. Backend and format
// overrides last for one editor session and never rewrite the manifest.
void px_browser_info(const char *mode,size_t nm,const char *role,size_t nr,
                     const char *issue,size_t ni,int format,int backend) {
    if(!copy(s.web_mode,sizeof s.web_mode,mode,nm) ||
       !copy(s.web_role,sizeof s.web_role,role,nr) ||
       !copy(s.web_issue,sizeof s.web_issue,issue,ni) ||
       (unsigned)backend>2 || format<1 || format>2) {
        SDL_strlcpy(s.web_issue,"Check browser settings",sizeof s.web_issue);
        format=1; backend=0;
    }
    s.saved_format=format;
    s.saved_backend=backend;
}
