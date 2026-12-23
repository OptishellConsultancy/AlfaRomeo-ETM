#include "a90_decoded_buffer.h"
#include "a90_frame_margin.h"
#include <stdlib.h>
#include <string.h>

/* Public GStreamer 1.8 ABI used by the A90 libraries. Only the stable
 * GstMeta/GstVideoMeta prefix through n_planes is read. */
typedef struct {
    void *memory;
    int flags;
    uint8_t *data;
    size_t size, maxsize;
    void *user_data[4], *reserved[4];
} A90GstMap;

typedef struct {
    unsigned meta_flags;
    const void *meta_info;
    void *buffer;
    int flags, format, id;
    unsigned width, height, n_planes;
} A90GstVideoMeta;

extern int gst_caps_is_fixed(const void *);
extern void *gst_caps_get_structure(const void *, unsigned);
extern int gst_structure_has_name(const void *, const char *);
extern int gst_structure_get_int(const void *, const char *, int *);
extern const char *gst_structure_get_string(const void *, const char *);
extern int gst_video_format_from_string(const char *);
extern unsigned long gst_video_meta_api_get_type(void);
extern unsigned long gst_video_crop_meta_api_get_type(void);
extern void *gst_buffer_get_meta(void *, unsigned long);
extern int gst_buffer_map(void *, A90GstMap *, int);
extern void gst_buffer_unmap(void *, A90GstMap *);
extern size_t gst_buffer_get_size(void *);
extern int gst_video_meta_map(void *, unsigned, A90GstMap *, void **, int *, int);
extern int gst_video_meta_unmap(void *, unsigned, A90GstMap *);
extern void *gst_element_get_static_pad(void *, const char *);
extern unsigned long gst_pad_add_probe(void *, unsigned, int (*)(void *, void *, void *),
                                       void *, void (*)(void *));
extern void *gst_pad_probe_info_get_buffer(void *);
extern void *gst_pad_get_current_caps(void *);
extern void gst_mini_object_unref(void *);
extern void gst_object_unref(void *);

enum { READ_MAP = 1, BUFFER_PROBE = 1 << 4, PROBE_OK = 1 };

static int chroma_margins(const uint8_t *data, size_t length, int stride,
                          unsigned width, unsigned components)
{
    const unsigned height = A90_FRAME_HEIGHT / 2, margin = A90_FRAME_MARGIN / 2;
    const unsigned row = width * components;
    if (stride < (int)row || length < row ||
        (size_t)stride > (length - row) / (height - 1))
        return 0;
    for (unsigned y = 0; y < margin; ++y) {
        const uint8_t *top = data + (size_t)y * stride;
        const uint8_t *bottom = data + (size_t)(height - 1 - y) * stride;
        for (unsigned x = 0; x < row; ++x) {
            if (top[x] != data[x % components] || bottom[x] != data[x % components])
                return 0;
        }
    }
    return 1;
}

static int check_plane(const uint8_t *data, size_t length, int stride,
                       unsigned plane, unsigned planes)
{
    if (plane == 0)
        return stride > 0 && a90_frame_margin_verify(
            data, length, (size_t)stride, A90_FRAME_WIDTH, A90_FRAME_HEIGHT, 1);
    return chroma_margins(data, length, stride, A90_FRAME_WIDTH / 2, planes == 2 ? 2 : 1);
}

static int check_meta(A90GstVideoMeta *meta, int format, unsigned planes)
{
    if (meta->width != A90_FRAME_WIDTH || meta->height != A90_FRAME_HEIGHT ||
        meta->format != format || meta->n_planes != planes)
        return 0;
    for (unsigned plane = 0; plane < planes; ++plane) {
        A90GstMap map = {0};
        void *pixels = NULL;
        int stride = 0;
        if (!gst_video_meta_map(meta, plane, &map, &pixels, &stride, READ_MAP))
            return 0;
        uintptr_t start = (uintptr_t)map.data, address = (uintptr_t)pixels;
        int valid = map.data && pixels && address >= start && address - start <= map.size &&
            check_plane(pixels, map.size - (address - start), stride, plane, planes);
        if (!gst_video_meta_unmap(meta, plane, &map) || !valid)
            return 0;
    }
    return 1;
}

int a90_decoded_buffer_has_wide_margins(const void *caps, void *buffer)
{
    if (!caps || !buffer || !gst_caps_is_fixed(caps) ||
        gst_buffer_get_meta(buffer, gst_video_crop_meta_api_get_type()))
        return 0;
    void *structure = gst_caps_get_structure(caps, 0);
    int width, height;
    if (!structure || !gst_structure_has_name(structure, "video/x-raw") ||
        !gst_structure_get_int(structure, "width", &width) ||
        !gst_structure_get_int(structure, "height", &height) ||
        width != A90_FRAME_WIDTH || height != A90_FRAME_HEIGHT)
        return 0;
    const char *format = gst_structure_get_string(structure, "format");
    const char *interlace = gst_structure_get_string(structure, "interlace-mode");
    if (!format || (interlace && strcmp(interlace, "progressive")))
        return 0;
    unsigned planes;
    if (!strcmp(format, "NV12") || !strcmp(format, "NV21"))
        planes = 2;
    else if (!strcmp(format, "I420") || !strcmp(format, "YV12"))
        planes = 3;
    else
        return 0;

    A90GstVideoMeta *meta = gst_buffer_get_meta(buffer, gst_video_meta_api_get_type());
    if (meta)
        return check_meta(meta, gst_video_format_from_string(format), planes);

    /* These dimensions align each plane naturally. Without VideoMeta,
     * accept only the negotiated format's exact default allocation size. */
    const size_t luma_size = A90_FRAME_WIDTH * A90_FRAME_HEIGHT;
    if (gst_buffer_get_size(buffer) != luma_size * 3 / 2)
        return 0;
    A90GstMap map = {0};
    if (!gst_buffer_map(buffer, &map, READ_MAP))
        return 0;
    int valid = map.data && map.size == luma_size * 3 / 2 &&
        check_plane(map.data, luma_size, A90_FRAME_WIDTH, 0, planes);
    size_t plane_size = luma_size / (2 * (planes - 1));
    unsigned stride = planes == 2 ? A90_FRAME_WIDTH : A90_FRAME_WIDTH / 2;
    for (unsigned plane = 1; valid && plane < planes; ++plane)
        valid = check_plane(map.data + luma_size + (plane - 1) * plane_size,
                            plane_size, stride, plane, planes);
    gst_buffer_unmap(buffer, &map);
    return valid;
}

typedef struct {
    void *sink;
    uint32_t (*begin)(void *);
    void (*finish)(void *, uint32_t);
} A90DecodedWatch;

static int observe(void *pad, void *info, void *context)
{
    const A90DecodedWatch *watch = context;
    uint32_t selection = watch->begin(watch->sink);
    if (selection) {
        void *caps = gst_pad_get_current_caps(pad);
        if (caps) {
            if (a90_decoded_buffer_has_wide_margins(caps, gst_pad_probe_info_get_buffer(info)))
                watch->finish(watch->sink, selection);
            gst_mini_object_unref(caps);
        }
    }
    return PROBE_OK;
}

int a90_watch_decoded_sink(void *sink, uint32_t (*begin)(void *),
                           void (*finish)(void *, uint32_t))
{
    if (!sink || !begin || !finish)
        return 0;
    void *pad = gst_element_get_static_pad(sink, "sink");
    if (!pad)
        return 0;
    A90DecodedWatch *watch = malloc(sizeof(*watch));
    if (!watch) {
        gst_object_unref(pad);
        return 0;
    }
    *watch = (A90DecodedWatch){sink, begin, finish};
    unsigned long id = gst_pad_add_probe(pad, BUFFER_PROBE, observe, watch, free);
    gst_object_unref(pad);
    if (!id)
        free(watch);
    return id != 0;
}
