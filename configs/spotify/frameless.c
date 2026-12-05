// Spotify-only CEF shim. Compile against headers matching /opt/spotify/libcef.so.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>

#include "include/capi/views/cef_window_capi.h"
#include "include/capi/views/cef_window_delegate_capi.h"

typedef cef_window_t *(*create_fn)(cef_window_delegate_t *);

static int CEF_CALLBACK frameless(cef_window_delegate_t *self, cef_window_t *window) {
    (void)self;
    (void)window;
    return 1;
}

static int CEF_CALLBACK no_buttons(cef_window_delegate_t *self, cef_window_t *window) {
    (void)self;
    (void)window;
    return 0;
}

cef_window_t *cef_window_create_top_level(cef_window_delegate_t *delegate) {
    create_fn real = (create_fn)dlsym(RTLD_NEXT, "cef_window_create_top_level");
    if (!real) {
        fputs("nexora-spotify-frameless: CEF hook unavailable\n", stderr);
        return NULL;
    }
    const size_t required =
        offsetof(cef_window_delegate_t, with_standard_window_buttons) +
        sizeof(delegate->with_standard_window_buttons);
    if (delegate && delegate->base.base.base.size >= required &&
        !getenv("NEXORA_SPOTIFY_FRAMELESS_DISABLE") &&
        !getenv("EVA_SPOTIFY_FRAMELESS_DISABLE")) {
        delegate->is_frameless = frameless;
        delegate->with_standard_window_buttons = no_buttons;
        if (getenv("NEXORA_SPOTIFY_FRAMELESS_DEBUG")) {
            fprintf(stderr, "nexora-spotify-frameless: patched CEF delegate size=%zu\n",
                    delegate->base.base.base.size);
        }
    }
    return real(delegate);
}
