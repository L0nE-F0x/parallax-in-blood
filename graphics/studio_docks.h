#pragma once
#include <stddef.h>
#include <stdint.h>

// Borrowed for one call. The layout and draw records live in studio_docks.blood
// and studio_widgets.blood. No pointer in either direction survives the call.
typedef struct { float x,y,w,h; } DockBox;
typedef struct {
    int32_t preferred[3];
    float panel[3],width,height,x,y,w,h;
    int32_t split,preview;
    float grab;
    int32_t folded;
    DockBox tree,inspector,shelf,bar;
} Docks;
enum { W_RECT=1, W_STROKE, W_TARGET, W_PLAIN, W_BOLD, W_MONO, W_CLIPPED, W_BUTTON, W_PRIMARY, W_SWATCH };
typedef struct {
    int32_t kind,ink,action;
    float x,y,w,h,size;
    char text[256];
} Widget;
typedef struct { int32_t count; float ox,oy; Widget list[32]; } Painting;
typedef struct { int32_t can_build,dirty,external,id,backend,format,saved_backend,saved_format; } BrowserTray;
_Static_assert(sizeof(Docks)==128 && sizeof(Widget)==288 && sizeof(Painting)==9228 && sizeof(BrowserTray)==32,"Studio widget ABI");

float px_dock_size(int,int,int,float,int,int);
void px_dock_load(Docks *,const char *,size_t);
int px_dock_save(const Docks *,char *,size_t);
void px_dock_layout(Docks *,float,float,int,int);
int px_dock_at(const Docks *,float,float);
int px_dock_drag(Docks *,int,float,float);
void px_dock_dividers(const Docks *,float,float,int,int,Painting *);
void px_dock_tabs(const Docks *,int,int,int,Painting *);
void px_inspect_review(const Docks *,const int *,size_t,const char *,size_t,Painting *);
void px_dock_review(const Docks *,const int *,size_t,const char *,size_t,Painting *);
void px_dock_invite(const Docks *,int,const char *,size_t,int,Painting *);
void px_dock_changes(const Docks *,const int *,size_t,const char *,size_t,int,int,Painting *);
void px_dock_profile(const Docks *,const int *,size_t,Painting *);
void px_dock_console(const Docks *,const char *,size_t,Painting *);
void px_dock_browser(const Docks *,const BrowserTray *,const char *,size_t,const char *,size_t,const char *,size_t,Painting *);

// Studio shelf geometry, capabilities and actions are defined in studio_shelf.blood.
typedef struct {
    int32_t first,fit,step,columns,last,slots,total,selected;
    uint8_t edit,place,assign,files;
    float left,top,width,height,row_height,right;
} Shelf;
typedef struct { float x,y; int32_t slot,active,add,menu,assign,file; } ShelfTile;
_Static_assert(sizeof(Shelf)==60 && sizeof(ShelfTile)==32,"Studio shelf ABI");
void px_shelf_layout(Shelf *,const Docks *,int,int,int,int,int,int,int,int);
void px_shelf_tile(const Shelf *,int,ShelfTile *);
void px_shelf_scroll(Shelf *,int,int);
int px_shelf_nav(Shelf *,int,int);
void px_shelf_titles(const char *,size_t,char *,size_t,int);
void px_shelf_confirm(const Docks *,int,int,const int *,size_t,const char *,size_t,const char *,size_t,int,Painting *);
