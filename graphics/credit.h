// The credit in Studio: a fixed link, never a URL from a project or an agent.
// Players and exported games show no credit. They belong to their makers.
#pragma once
#include <SDL3/SDL.h>
#include "ui.h"

static inline float px_credit_width(float size) {
    return ui_measure(UI_SANS,size,"Built by ") + ui_measure(UI_BOLD,size,"ApexForge");
}

static inline bool px_credit_open(void) {
    if(SDL_OpenURL("https://ame-apexforge.org/")) return true;
    SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,"Cannot open ApexForge in the browser: %s",SDL_GetError());
    return false;
}
