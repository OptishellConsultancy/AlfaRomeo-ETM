#include "a90_stream_reconfigure.h"
#include <stddef.h>

/* Stable GStreamer 1.x / GLib C ABI. These declarations avoid depending on
 * target development headers; all referenced symbols were verified in the
 * A90 root filesystem. No compiler-private GStreamer struct access. */
typedef unsigned long GType;
extern void *gst_element_factory_make(const char *, const char *);
extern int gst_bin_add(void *, void *);
extern int gst_bin_remove(void *, void *);
extern int gst_element_link(void *, void *);
extern void gst_element_unlink(void *, void *);
extern void gst_object_unref(void *);
extern void *gst_caps_new_simple(const char *, const char *, ...);
extern void gst_mini_object_unref(void *);
extern void *gst_mini_object_ref(void *);
extern unsigned gst_caps_get_size(const void *);
extern void *gst_caps_get_structure(const void *, unsigned);
extern int gst_structure_has_name(const void *, const char *);
extern int gst_structure_get_int(const void *, const char *, int *);
extern GType gst_fraction_get_type(void);
extern void g_object_set(void *, const char *, ...);
extern int gst_element_get_state(void *, int *, int *, uint64_t);
extern GType gst_video_overlay_get_type(void);
extern int g_type_check_instance_is_a(void *, GType);
extern int gst_video_overlay_set_render_rectangle(void *, int, int, int, int);

enum {
    G_TYPE_INT = 6 << 2,
    G_TYPE_STRING = 16 << 2,
    GST_STATE_VOID_PENDING = 0,
    GST_STATE_NULL = 1,
    GST_STATE_CHANGE_SUCCESS = 1
};

#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(A90Ticket) == 16, "A90 ticket size");
_Static_assert(offsetof(A90Ticket, type) == 4, "A90 ticket type offset");
_Static_assert(offsetof(A90Ticket, buffer) == 8, "A90 ticket buffer offset");
_Static_assert(offsetof(A90Ticket, profile) == 12, "A90 ticket payload offset");
#endif

static int dimensions(unsigned profile, int *width, int *height)
{
    if (profile == A90_PROFILE_SMALL) {
        *width = 800;
        *height = 480;
    } else if (profile == A90_PROFILE_WIDE) {
        *width = 1280;
        *height = 720;
    } else {
        return 0;
    }
    return 1;
}

static void *make_caps(int width, int height)
{
    return gst_caps_new_simple("video/x-h264",
        "stream-format", (GType)G_TYPE_STRING, "byte-stream",
        "framerate", gst_fraction_get_type(), 0, 1,
        "alignment", (GType)G_TYPE_STRING, "au",
        "width", (GType)G_TYPE_INT, width,
        "height", (GType)G_TYPE_INT, height,
        NULL);
}

static int stopped(void *pipeline)
{
    int state = -1, pending = -1;
    return gst_element_get_state(pipeline, &state, &pending, 0)
            == GST_STATE_CHANGE_SUCCESS
        && state == GST_STATE_NULL && pending == GST_STATE_VOID_PENDING;
}

int a90_stream_attach_factory(A90Stream *s, void *pipeline, void *source,
                             void *parser, void *overlay, void *caps)
{
    if (!s || s->pipeline || s->filter || s->overlay || s->profile
        || s->fallback_caps || !caps
        || !pipeline || !source || !parser || !overlay || source == parser
        || !stopped(pipeline)
        || !g_type_check_instance_is_a(overlay, gst_video_overlay_get_type()))
        return 0;
    int width = 0, height = 0;
    if (gst_caps_get_size(caps) != 1)
        return 0;
    void *structure = gst_caps_get_structure(caps, 0);
    if (!structure || !gst_structure_has_name(structure, "video/x-h264")
        || !gst_structure_get_int(structure, "width", &width)
        || !gst_structure_get_int(structure, "height", &height)
        || width != 800 || height != 480)
        return 0;
    void *filter = gst_element_factory_make("capsfilter", NULL);
    if (!filter)
        return 0;
    g_object_set(filter, "caps", caps, NULL);
    if (!gst_bin_add(pipeline, filter)) {
        gst_object_unref(filter);
        return 0;
    }
    if (!gst_element_link(source, filter)) {
        gst_bin_remove(pipeline, filter);
        return 0;
    }
    if (!gst_element_link(filter, parser)) {
        gst_element_unlink(source, filter);
        gst_bin_remove(pipeline, filter);
        return 0;
    }
    /* Keep factory startup geometry. The factory init still owns its first
     * render-rectangle call, after assigning the Wayland surface handle. */
    s->pipeline = pipeline;
    s->filter = filter;
    s->overlay = overlay;
    s->profile = A90_PROFILE_SMALL;
    s->fallback_caps = gst_mini_object_ref(caps);
    return 1;
}

int a90_stream_attach(A90Stream *s, void *pipeline, void *source,
                      void *parser, void *overlay)
{
    void *caps = make_caps(800, 480);
    if (!caps)
        return 0;
    int result = a90_stream_attach_factory(s, pipeline, source, parser, overlay, caps);
    gst_mini_object_unref(caps);
    return result;
}

A90Result a90_stream_dispatch(A90Stream *s, const A90Ticket *t)
{
    if (!t || t->type != A90_TICKET_RECONFIGURE)
        return A90_NOT_HANDLED;
    int width, height, old_width, old_height;
    if (!s || !s->pipeline || !s->filter || !s->overlay || !s->fallback_caps || t->buffer
        || !dimensions(t->profile, &width, &height)
        || !dimensions(s->profile, &old_width, &old_height))
        return A90_REJECTED;
    /* Media Stop flushes the factory stream without necessarily changing
     * pipeline state. Repeat Start with the already applied profile is an
     * acknowledgement only; no caps, geometry or state are changed. */
    if (s->profile == t->profile)
        return A90_APPLIED;
    if (!stopped(s->pipeline))
        return A90_REJECTED;
    void *caps = t->profile == A90_PROFILE_SMALL
        ? gst_mini_object_ref(s->fallback_caps) : make_caps(width, height);
    if (!caps)
        return A90_REJECTED;
    /* The compositor is the selected crop owner. The streaming rectangle
     * remains coded size (1280x720), not the 1280x480 active rectangle.
     * If the native overlay rejects geometry, retain the previous caps.
     * The overlay interface returns false when no setter is implemented. */
    if (!gst_video_overlay_set_render_rectangle(s->overlay,0,0,width,height)) {
        gst_mini_object_unref(caps);
        return A90_REJECTED;
    }
    g_object_set(s->filter, "caps", caps, NULL);
    gst_mini_object_unref(caps);
    s->profile = t->profile;
    return A90_APPLIED;
}

void a90_stream_reset(A90Stream *s)
{
    if (s) {
        if (s->fallback_caps)
            gst_mini_object_unref(s->fallback_caps);
        s->fallback_caps = NULL;
        s->pipeline = NULL;
        s->filter = NULL;
        s->overlay = NULL;
        s->profile = 0;
    }
}
