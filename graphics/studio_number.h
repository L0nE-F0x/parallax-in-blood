// Numeric entry is a single edit. Pass the exact integer through the existing
// ten-float input buffer. Only Blood mutates placements or records history.
static const int number_low[]={-1850,1,-1850,0},number_high[]={1850,100,1850,359};
static const char *const number_title[]={"Position X","Height","Position Z","Rotation","Above ground"};
static int number_axis(void) { return s.number==EXACT_LIFT?4:s.number-EXACT_X; }
// Hundredths of a metre and tenths of a degree in the large world.
static const int far_low[]={-409600,1,-409600,0,-5000},far_high[]={409599,20000,409599,3599,50000};
static int number_now(void) { return s.far_number?far_thing.at[number_axis()]:s.values[number_axis()]; }
static bool far_valid(int *out) {
    int i=number_axis(),digits=0,after=-1,places=i==3?1:2,value=0;
    if((unsigned)i>=5 || s.invalid_number || !*s.numeric) return false;
    for(const char *p=s.numeric+(*s.numeric=='-');*p;p++) {
        if((*p=='.' || *p==',') && after<0) { after=0; continue; }
        if(*p<'0' || *p>'9' || digits==7 || after==places) return false;
        value=value*10+*p-'0'; digits++;
        if(after>=0) after++;
    }
    if(!digits) return false;
    for(int k=SDL_max(after,0);k<places;k++) {
        if(value>9999999) return false;
        value*=10;
    }
    if(*s.numeric=='-') value=-value;
    if(value<far_low[i] || value>far_high[i]) return false;
    *out=value;
    return true;
}
static bool number_valid(int *out) {
    if(s.far_number) return far_valid(out);
    int i=number_axis();
    if((unsigned)i>=4 || s.invalid_number || !*s.numeric) return false;
    const char *digits=s.numeric+(*s.numeric=='-');
    if(!*digits || digits[strspn(digits,"0123456789")]) return false;
    char *end;
    long value=strtol(s.numeric,&end,10);
    if(*end || value<number_low[i] || value>number_high[i]) return false;
    *out=(int)value;
    return true;
}
static void number_input(const char *text) {
    // Keep malformed printable text visible, even across separate events.
    // A dropped decimal point or overflow must never become a different edit.
    size_t n=s.replace_value?0:strlen(s.numeric);
    if(s.replace_value) s.invalid_number=false;
    if(!*text) return;
    if(strlen(text)>=sizeof s.numeric-n || text[strspn(text,"-+0123456789., ")]) {
        s.invalid_number=true;
        s.replace_value=false;
        return;
    }
    SDL_strlcpy(s.numeric+n,text,sizeof s.numeric-n);
    s.replace_value=false;
}
static int number_key(SDL_Keycode k,bool ctrl) {
    if(k==SDLK_ESCAPE) return CANCEL;
    if(k==SDLK_RETURN || k==SDLK_KP_ENTER) return CONFIRM;
    if(ctrl && k==SDLK_A) s.replace_value=true;
    if(k==SDLK_BACKSPACE || k==SDLK_DELETE) {
        if(s.invalid_number) { s.invalid_number=false; s.replace_value=true; }
        size_t n=strlen(s.numeric);
        s.numeric[s.replace_value || ctrl || !n || k==SDLK_DELETE?0:n-1]=0;
        s.replace_value=false;
    }
    return 0;
}
static int number_action(int action) {
    if(!s.number) {
        if(!far_on() && (s.mode || s.kind!=2 || !s.count || s.none || action==EXACT_LIFT)) return 0;
        if(!SDL_StartTextInput(s.window)) { notice("Text entry is unavailable."); return 0; }
        s.number=action;
        s.number_from_focus=focused_action==action;
        focus_clear();
        s.far_number=far_on();
        s.invalid_number=false;
        s.replace_value=true;
        s.drag=false;
        if(s.far_number) SDL_snprintf(s.numeric,sizeof s.numeric,"%.*f",number_axis()==3?1:2,number_now()*(number_axis()==3?.1:.01));
        else SDL_snprintf(s.numeric,sizeof s.numeric,"%d",number_now());
    } else {
        if(action==CONFIRM && number_valid(&s.entered)) {
            s.entered_axis=number_axis();
            action=SET_TRANSFORM;
        } else if(action!=CANCEL && action!=QUIT) return 0;
        SDL_StopTextInput(s.window);
        if(s.number_from_focus && action!=QUIT) focused_action=s.number;
        s.number=0;
    }
    s.nhits=0;
    return action==SET_TRANSFORM || action==QUIT?action:0;
}
static void number_draw(void) {
    static const char *units[]={"metres","metres","metres","degrees","metres"};
    int i=number_axis(),value;
    bool valid=number_valid(&value);
    const StudioPalette *p=palette_ui=body_palette();
    unsigned color=valid?charcoal.accent:charcoal.warning;
    float x=s.w/2-247,y=s.h/2-149;
    char text[128];
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x040407b8);
    horizon_panel(x,y,494,298,16);
    if(s.far_number && far_thing.kind&1) SDL_strlcpy(text,"LARGE WORLD",sizeof text);
    else SDL_snprintf(text,sizeof text,"TRANSFORM   /   #%d",s.far_number?far_thing.id:node_id((size_t)s.selected));
    mono(x+28,y+21,13,p->accent,text);
    clipped(x+210,y+20,254,14,p->muted,s.far_number?far_thing.name:model_title(s.slot));
    bold(x+27,y+51,25,p->text,number_title[i]);
    horizon_well(x+28,y+103,438,63,valid);
    if(!valid) ui_outline(x+28,y+103,438,63,11,1.5f,color);
    float w=ui_measure(UI_MONO,25,s.numeric);
    if(s.replace_value && w) ui_rect(x+42,y+116,w+8,36,4,well_selection);
    else ui_rect(x+48+w,y+118,2,32,1,color);
    mono(x+46,y+121,25,well_text,s.numeric);
    label(x+447-ui_width(16,units[i]),y+123,16,well_muted,units[i]);
    double part=i==3?.1:.01;
    if(s.far_number) SDL_snprintf(text,sizeof text,"Enter a number from %g to %g.",far_low[i]*part,far_high[i]*part);
    else SDL_snprintf(text,sizeof text,"Enter a whole number from %d to %d.",number_low[i],number_high[i]);
    label(x+28,y+180,15,valid?p->muted:p->warning,s.invalid_number?"Invalid input. Clear the field with Backspace.":text);
    button(x+28,y+230,151,42,"Cancel    Esc",CANCEL,false);
    button(x+299,y+230,167,42,"Apply    Enter",valid?CONFIRM:0,true);
}
