// Names and group paths belong to the Blood scene. The tree is just an index
// for drawing rows. Never reorder the source records or use a row as an ID.
int px_scene_node(int index,int active,const char *name,size_t n,const char *group,size_t g) {
    if((unsigned)index>=PROP_LIMIT || (unsigned)active>7 || !name || !group || n!=24 || g!=39) return -1;
    SceneNode *node=&s.nodes[index];
    if(memcmp(node->group,group,g)) s.tree_dirty=true;
    memcpy(node->name,name,n); node->name[n]=0;
    memcpy(node->group,group,g); node->group[g]=0;
    node->active=active&1;
    node->hidden=(active&2)!=0;
    node->locked=(active&4)!=0;
    prop_select((size_t)index,node->active);
    return 0;
}
int px_node_input(char *out,size_t cap) {
    size_t size=strlen(s.node_text);
    if(!out || cap<size) return -1;
    memcpy(out,s.node_text,size);
    return (int)size;
}
enum { LARGE_GROUP=12 };
static void build_branches(void) {
    // Rows of the last scene, to keep what is open and closed.
    static Branch old[BRANCH_LIMIT];
    int before=s.nbranches;
    memcpy(old,s.branches,(size_t)before*sizeof *old);
    // At most three directory entries per object. Paths have been validated
    // by the loader. Guard the allocation here as well at the native boundary.
    s.nbranches=0;
    for(int i=0;i<s.count;i++) {
        const char *path=s.nodes[i].group;
        int parent=-1;
        for(int depth=0;depth<3 && *path;depth++) {
            const char *end=strchr(path,'/');
            size_t n=end?(size_t)(end-s.nodes[i].group):strlen(s.nodes[i].group);
            int k=0;
            while(k<s.nbranches && (strlen(s.branches[k].path)!=n ||
                  memcmp(s.branches[k].path,s.nodes[i].group,n))) k++;
            if(k==s.nbranches) {
                if(k==BRANCH_LIMIT || n>=sizeof s.branches[k].path) break;
                s.branches[k]=(Branch){.parent=parent,.depth=depth};
                memcpy(s.branches[k].path,s.nodes[i].group,n);
                s.nbranches++;
            }
            parent=k;
            s.branches[k].total++;
            if(!end) break;
            path=end+1;
        }
        s.parents[i]=parent;
        if(parent>=0) s.branches[parent].own++;
    }
    // A long list starts closed, or it would push everything else away.
    for(int k=0;k<s.nbranches;k++) {
        Branch *b=&s.branches[k];
        int i=0;
        while(i<before && strcmp(old[i].path,b->path)) i++;
        b->closed=i<before?old[i].closed:b->own>=LARGE_GROUP;
    }
    s.tree_dirty=false;
}
// Expose the current damage source without changing the saved expansion.
static bool branch_closed(const Branch *branch) {
    return branch->closed && !(s.review[0] && branch->marked);
}
static void collect_rows(int parent,int depth) {
    for(int i=0;i<s.nbranches;i++) if(s.branches[i].parent==parent) {
        s.rows[s.nrows++]=(OutlineRow){BRANCH+i,depth};
        if(!branch_closed(&s.branches[i])) collect_rows(i,depth+1);
    }
    for(int i=0;i<s.count;i++) if(s.parents[i]==parent)
        s.rows[s.nrows++]=(OutlineRow){ENTITY+i,depth};
}
static void update_tree(bool changed,bool count_changed) {
    bool rebuild=s.tree_dirty || count_changed;
    if(rebuild) build_branches();
    s.nactive=0;
    for(int i=0;i<s.nbranches;i++) s.branches[i].marked=s.branches[i].hidden=s.branches[i].locked=0;
    for(int i=0;i<s.count;i++) for(int p=s.parents[i];p>=0;p=s.branches[p].parent) {
        s.branches[p].hidden+=s.nodes[i].hidden;
        s.branches[p].locked+=s.nodes[i].locked;
    }
    for(int i=0;i<s.count;i++) if(s.review[0]?s.review[6]==i+1:s.nodes[i].active || (!s.none && s.selected==i)) {
        s.nactive++;
        for(int p=s.parents[i];p>=0;p=s.branches[p].parent) s.branches[p].marked++;
    }
    if(!s.count) { s.nrows=0; s.scroll=0; return; }
    if(changed || s.reveal) {
        // Open the way to the selected object, but not a group chosen as a whole.
        if(!s.review[0] && !s.none) for(int p=s.parents[s.selected];p>=0;p=s.branches[p].parent)
            if(s.nactive<2 || s.branches[p].marked<s.branches[p].total) s.branches[p].closed=false;
    }
    if(rebuild || changed || s.reveal || !s.nrows) {
        s.nrows=0;
        collect_rows(-1,0);
        s.reveal=true;
    }
}
// The eye and the lock at the end of a row. They show when they are set, and
// both below the mouse. Returns how much room they took.
static float row_marks(float right,float y,bool hover,bool hidden,bool locked,int eye,int lock) {
    const StudioPalette *p=palette_ui;
    if(!hover && !hidden && !locked) return 0;
    if(hover || locked) {
        bool over=inside(right-24,y,24,28);
        unsigned c=over || locked?p->text:p->muted;
        float x=right-12,yy=y+15;
        ui_rect(x-5,yy-1,10,8,1.5f,c);
        // Open, the bow stands to the side.
        float bow=locked?0:4;
        ui_line(x-3+bow,yy-1,x-3+bow,yy-5,1.6f,c);
        ui_line(x-3+bow,yy-5,x+3+bow,yy-5,1.6f,c);
        if(locked) ui_line(x+3,yy-5,x+3,yy-1,1.6f,c);
        else ui_line(x+3+bow,yy-5,x+3+bow,yy-3,1.6f,c);
        hit(right-24,y,24,28,lock);
    }
    if(hover || hidden) {
        bool over=inside(right-50,y,26,28);
        unsigned c=over || hidden?p->text:p->muted;
        float x=right-37,yy=y+14,px=0,py=0;
        for(int side=-1;side<2;side+=2) for(int i=0;i<=6;i++) {
            float u=i/6.f,xx=x-8+16*u,v=yy+side*4.6f*sinf(u*3.14159f);
            if(i) ui_line(px,py,xx,v,1.5f,c);
            px=xx; py=v;
        }
        ui_rect(x-2,yy-2,4,4,2,c);
        if(hidden) ui_line(x-7,yy+6,x+7,yy-6,1.8f,c);
        hit(right-50,y,26,28,eye);
    }
    return 52;
}
static void outliner(float left,float bottom,bool edit,float ox,float oy) {
    const StudioPalette *p=palette_ui;
    char buf[96];
    bool multi=s.nactive>1;
    if(multi) SDL_snprintf(buf,sizeof buf,"%d SELECTED",s.nactive);
    else SDL_strlcpy(buf,"OBJECTS",sizeof buf);
    mono(ox+16,oy+206,12,multi?p->accent:p->muted,buf);
    int rows=SDL_max(0,(int)((bottom-293)/29));
    float right=ox+left;
    s.tree_fit=rows;
    if(s.reveal) {
        for(int i=0;i<s.nrows;i++) if(s.rows[i].action==ENTITY+(s.review[0]?s.review[6]-1:s.selected) &&
            (i<s.scroll || i>=s.scroll+rows)) s.scroll=i-rows/2;
        s.reveal=false;
    }
    s.scroll=SDL_clamp(s.scroll,0,SDL_max(0,s.nrows-rows));
    if(s.nrows>rows) {
        float height=29.f*rows;
        ui_rect(right-7,oy+239,2,height,1,p->line);
        ui_rect(right-8,oy+239+height*s.scroll/s.nrows,3,height*rows/s.nrows,1,p->muted);
    }
    if(edit && s.nactive) button(right-93,oy+200,80,28,"Group...",GROUP_NODES,false);
    for(int i=s.scroll;i<s.nrows && i<s.scroll+rows;i++) {
        OutlineRow row=s.rows[i];
        float y=oy+239+(i-s.scroll)*29,x=ox+18+row.depth*13;
        bool hover=inside(ox+8,y,left-16,28);
        if(row.action>=BRANCH) {
            int b=row.action-BRANCH;
            const Branch *dir=&s.branches[b];
            bool marked=dir->total==dir->marked;
            choice_row(ox+8,y,left-16,28,marked,hover);
            unsigned color=dir->marked?p->accent:p->muted;
            if(branch_closed(dir)) {
                ui_line(x,y+10,x+5,y+14,2,color); ui_line(x+5,y+14,x,y+18,2,color);
            } else {
                ui_line(x-1,y+12,x+3,y+16,2,color); ui_line(x+3,y+16,x+7,y+12,2,color);
            }
            ui_line(x+15,y+11,x+15,y+8,1.4f,color);
            ui_line(x+15,y+8,x+21,y+8,1.4f,color);
            ui_line(x+21,y+8,x+24,y+11,1.4f,color);
            ui_outline(x+15,y+11,16,10,2,1.4f,color);
            if(!s.review[0]) hit(x-9,y,22,28,FOLD+b);
            if(edit) hit(x+13,y,right-x-23,28,row.action);
            bool gone=dir->hidden==dir->total;
            float size=edit?row_marks(right-10,y,hover,gone,dir->locked==dir->total,HIDE_BRANCH+b,LOCK_BRANCH+b):0;
            if(!size) {
                SDL_snprintf(buf,sizeof buf,"%d",dir->total);
                size=ui_measure(UI_MONO,12,buf);
                mono(right-18-size,y+6,12,p->muted,buf);
            }
            clipped(x+38,y+4,right-x-65-size,14,gone?p->disabled:p->text,leaf(dir->path));
        } else {
            int index=row.action-ENTITY;
            const SceneNode *item=&s.nodes[index];
            bool primary=s.review[0]?index+1==s.review[6]:index==s.selected && !s.none;
            bool active=primary || (!s.review[0] && item->active);
            if(active && !primary) ui_rect(ox+8,y,left-16,28,7,p->selected);
            else choice_row(ox+8,y,left-16,28,primary,hover);
            if(row.depth) ui_line(x-8,y,x-8,y+28,1,p->line);
            int slot=node_slot((size_t)index);
            picture(slot,x-5,y+1,32,26,active?p->accent:p->muted);
            const char *name=*item->name?item->name:model_title(slot);
            if(edit) hit(ox+8,y,left-16,28,row.action);
            float code=edit?row_marks(right-10,y,hover,item->hidden,item->locked,HIDE_OBJECT+index,LOCK_OBJECT+index):0;
            if(!code) {
                SDL_snprintf(buf,sizeof buf,"#%d",node_id((size_t)index));
                code=ui_measure(UI_MONO,11,buf);
                mono(right-18-code,y+7,11,primary?p->accent:p->muted,buf);
            }
            clipped(x+32,y+4,right-x-58-code,13,item->hidden?p->disabled:p->text,name);
        }
    }
    if(!s.count) {
        bold(ox+24,oy+248,14,p->text,"No objects yet");
        clipped(ox+24,oy+272,left-36,13,p->muted,s.grid?"Click a shape below to place":"Click + Add below to place");
        clipped(ox+24,oy+291,left-36,13,p->muted,"the first one.");
    }
    float width=(left-38)/2;
    if(multi) {
        button(ox+15,oy+bottom-45,width,31,"Ungroup",edit?UNGROUP_NODES:0,false);
        button(ox+left/2+3,oy+bottom-45,width,31,"Clear",edit?ENTITY+s.selected:0,false);
    } else {
        edit_button(ox+15,oy+bottom-45,width,31,"Duplicate",'n',edit && ((s.nactive && s.count<PROP_LIMIT) || far_on()));
        edit_button(ox+left/2+3,oy+bottom-45,width,31,"Remove",'x',edit && (s.nactive || far_on()));
    }
}
// Only accept text the project and MCP formats can represent exactly.
// Never silently drop a separator, truncation or unsupported character.
static bool node_valid(void) {
    if(s.bad_text) return false;
    if(!*s.node_text) return true;
    int parts=1;
    bool start=true;
    const char *q=s.node_text;
    for(;*q;q++) {
        if(*q=='/' && s.node_edit==GROUP_NODES) {
            if(start || q[-1]==' ' || ++parts>3) return false;
            start=true;
        } else {
            if(!SDL_isalnum((unsigned char)*q) && (start || !strchr(" _-",*q))) return false;
            start=false;
        }
    }
    return !start && q[-1]!=' ';
}
static void node_type(const char *text) {
    size_t len=s.replace_value?0:strlen(s.node_text),n=strlen(text);
    if(!n) return;
    if(s.replace_value) s.bad_text=false;
    s.replace_value=false;
    if(len+n>(s.node_edit==RENAME_NODE?24u:39u)) { s.bad_text=true; return; }
    for(size_t i=0;i<n;i++) if((unsigned char)text[i]<32 || (unsigned char)text[i]>126) {
        s.bad_text=true; return;
    }
    memcpy(s.node_text+len,text,n+1);
}
static int node_key(SDL_Keycode k,bool ctrl) {
    if(k==SDLK_ESCAPE) return CANCEL;
    if(k==SDLK_RETURN || k==SDLK_KP_ENTER) return CONFIRM;
    if(k==SDLK_A && ctrl) s.replace_value=true;
    if(k==SDLK_BACKSPACE || k==SDLK_DELETE) {
        size_t n=strlen(s.node_text);
        s.node_text[s.bad_text || s.replace_value || ctrl || !n || k==SDLK_DELETE?0:n-1]=0;
        s.replace_value=s.bad_text=false;
    }
    return 0;
}
static int node_action(int action) {
    if(s.node_edit) {
        if(action==CONFIRM && node_valid()) action=s.node_edit==RENAME_NODE?SET_NAME:SET_GROUP;
        else if(action!=CANCEL && action!=QUIT) return 0;
        SDL_StopTextInput(s.window);
        s.node_edit=s.nhits=0;
        return action==CANCEL?0:action;
    }
    if(action>=FOLD && action<FOLD+s.nbranches) {
        Branch *dir=&s.branches[action-FOLD];
        dir->closed=!dir->closed;
        s.nrows=0;
        collect_rows(-1,0);
        s.nhits=0;
        return 0;
    }
    if(s.mode || !s.count || s.kind!=2) return 0;
    if(s.none && (action==RENAME_NODE || action==GROUP_NODES || action==UNGROUP_NODES)) return 0;
    if(action>=BRANCH && action<BRANCH+s.nbranches) {
        SDL_strlcpy(s.node_text,s.branches[action-BRANCH].path,sizeof s.node_text);
        return SELECT_GROUP;
    }
    if(on_branch(action)) {
        bool lock=action>=LOCK_BRANCH;
        SDL_strlcpy(s.node_text,s.branches[action-(lock?LOCK_BRANCH:HIDE_BRANCH)].path,sizeof s.node_text);
        return lock?LOCK_GROUP:HIDE_GROUP;
    }
    if(action==UNGROUP_NODES) { s.node_text[0]=0; return SET_GROUP; }
    if(action==RENAME_NODE && s.nactive>1) return 0;
    if(!SDL_StartTextInput(s.window)) { notice("Text entry is unavailable."); return 0; }
    s.node_edit=action;
    const SceneNode *item=&s.nodes[s.selected];
    SDL_strlcpy(s.node_text,action==RENAME_NODE?item->name:item->group,sizeof s.node_text);
    s.bad_text=s.drag=false;
    s.replace_value=true;
    s.nhits=0;
    return 0;
}
static void node_dialog(void) {
    bool naming=s.node_edit==RENAME_NODE,valid=node_valid();
    const StudioPalette *p=palette_ui=body_palette();
    float x=s.w/2-292,y=s.h/2-156;
    char text[96];
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x040407b8);
    horizon_panel(x,y,584,312,16);
    if(naming) SDL_snprintf(text,sizeof text,"OBJECT   /   #%d",node_id((size_t)s.selected));
    else SDL_snprintf(text,sizeof text,"OUTLINER   /   %d SELECTED",s.nactive);
    mono(x+28,y+21,13,p->accent,text);
    bold(x+27,y+52,25,p->text,naming?"Rename object":"Group selection");
    SDL_snprintf(text,sizeof text,"%zu / %d",strlen(s.node_text),naming?24:39);
    mono(x+490,y+61,13,p->muted,text);
    horizon_well(x+28,y+103,528,56,valid);
    if(!valid) ui_outline(x+28,y+103,528,56,10,1.5f,charcoal.warning);
    float width=ui_measure(UI_MONO,19,s.node_text);
    if(s.replace_value && width) ui_rect(x+39,y+116,width+8,30,3,well_selection);
    else ui_rect(x+43+width,y+118,2,25,1,valid?charcoal.accent:charcoal.warning);
    mono(x+43,y+118,19,well_text,s.node_text);
    label(x+28,y+173,14,valid?p->muted:p->warning,s.bad_text?"Unsupported or too long. Backspace clears the field.":
          !valid?"Start each part with a letter or digit. Check spaces and separators.":
          naming?"Letters, numbers, spaces, hyphens and underscores. Clear to use the model.":
          "Use up to three levels, like Harbor/Pier/Lamps. Clear to ungroup.");
    label(x+28,y+198,13,p->muted,naming?"The stable object ID stays the same.":"Ctrl-click objects to select more than one before grouping.");
    button(x+28,y+244,151,42,"Cancel    Esc",CANCEL,false);
    button(x+388,y+244,168,42,"Apply    Enter",valid?CONFIRM:0,true);
}
