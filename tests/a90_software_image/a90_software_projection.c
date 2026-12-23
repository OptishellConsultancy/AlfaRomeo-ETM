/* Real GStreamer decode and composition with the A90 desktop owner.
 * The test owns the surface lifecycle and implements the ILM ABI in software. */
#include <assert.h>
#include <string.h>
#include <gst/app/gstappsink.h>
#include <gst/app/gstappsrc.h>
#include <gst/video/video.h>

#include "a90_ilm_abi.h"
#include "a90_decoded_buffer.h"
#include "a90_projection_push.h"
#include "a90_projection_desktop_owner.c"

static A90Geometry live, pending;
static const A90Geometry factory = {
    {0, 0, 800, 480}, {0, 0, 800, 480}, {0, 0, 800, 480}, {0, 0, 800, 480}
};
static unsigned commits;

int ilm_getPropertiesOfSurface(uint32_t id, SurfaceProperties *out)
{
    assert(id == 30);
    *out = (SurfaceProperties){0};
    out->rectangles.source = live.surface_source;
    out->rectangles.destination = live.surface_destination;
    return 0;
}

int ilm_getPropertiesOfLayer(uint32_t id, LayerProperties *out)
{
    assert(id == 300);
    *out = (LayerProperties){0};
    out->source = live.layer_source;
    out->destination = live.layer_destination;
    return 0;
}

int ilm_surfaceSetSourceRectangle(uint32_t id, uint32_t x, uint32_t y,
                                 uint32_t w, uint32_t h)
{
    assert(id == 30);
    pending.surface_source = (A90Rect){x, y, w, h};
    return 0;
}

int ilm_surfaceSetDestinationRectangle(uint32_t id, uint32_t x, uint32_t y,
                                      uint32_t w, uint32_t h)
{
    assert(id == 30);
    pending.surface_destination = (A90Rect){x, y, w, h};
    return 0;
}

int ilm_layerSetSourceRectangle(uint32_t id, uint32_t x, uint32_t y,
                               uint32_t w, uint32_t h)
{
    assert(id == 300);
    pending.layer_source = (A90Rect){x, y, w, h};
    return 0;
}

int ilm_layerSetDestinationRectangle(uint32_t id, uint32_t x, uint32_t y,
                                    uint32_t w, uint32_t h)
{
    assert(id == 300);
    pending.layer_destination = (A90Rect){x, y, w, h};
    return 0;
}

int ilm_commitChanges(void)
{
    live = pending;
    ++commits;
    return 0;
}

static uint32_t begin_frame(void *sink)
{
    const int *seen = g_object_get_data(sink, "wide-margin-seen");
    return *seen ? 0 : 1;
}

static void finish_frame(void *sink, uint32_t selection)
{
    int *seen = g_object_get_data(sink, "wide-margin-seen");
    assert(selection == 1);
    *seen = 1;
}

static GstSample *run_pipeline(const char *description, GstCaps *caps, GstBuffer *input,
                               int *wide_margin_seen)
{
    GError *error = NULL;
    GstElement *pipeline = gst_parse_launch(description, &error);
    if (!pipeline || error)
        g_error("Could not create pipeline: %s", error ? error->message : description);
    GstElement *source = gst_bin_get_by_name(GST_BIN(pipeline), "input");
    GstElement *sink = gst_bin_get_by_name(GST_BIN(pipeline), "output");
    assert(source && sink);
    if (wide_margin_seen) {
        g_object_set_data(G_OBJECT(sink), "wide-margin-seen", wide_margin_seen);
        assert(a90_watch_decoded_sink(sink, begin_frame, finish_frame));
    }
    gst_app_src_set_caps(GST_APP_SRC(source), caps);
    assert(gst_element_set_state(pipeline, GST_STATE_PLAYING) != GST_STATE_CHANGE_FAILURE);
    assert(gst_app_src_push_buffer(GST_APP_SRC(source), gst_buffer_ref(input)) == GST_FLOW_OK);
    assert(gst_app_src_end_of_stream(GST_APP_SRC(source)) == GST_FLOW_OK);
    /* The owner thread consumes the decoded or rendered sample. */
    GstSample *sample = gst_app_sink_try_pull_sample(GST_APP_SINK(sink), 5 * GST_SECOND);
    if (!sample) {
        GstBus *bus = gst_element_get_bus(pipeline);
        GstMessage *message = gst_bus_pop_filtered(bus, GST_MESSAGE_ERROR);
        if (message)
            gst_message_parse_error(message, &error, NULL);
        g_error("No output sample: %s", error ? error->message : description);
    }
    gst_element_set_state(pipeline, GST_STATE_NULL);
    gst_object_unref(sink);
    gst_object_unref(source);
    gst_object_unref(pipeline);
    return sample;
}

static GstSample *decode_pattern(unsigned width, unsigned height, unsigned margin)
{
    GstVideoInfo info;
    assert(gst_video_info_set_format(&info, GST_VIDEO_FORMAT_I420, width, height));
    info.fps_n = 30;
    info.fps_d = 1;
    GstBuffer *buffer = gst_buffer_new_allocate(NULL, info.size, NULL);
    assert(gst_buffer_memset(buffer, 0, 128, info.size) == info.size);
    GstVideoFrame frame;
    assert(gst_video_frame_map(&frame, &info, buffer, GST_MAP_WRITE));
    uint8_t *luma = GST_VIDEO_FRAME_PLANE_DATA(&frame, 0);
    for (unsigned y = 0; y < height; ++y) {
        uint8_t *line = luma + (size_t)y * GST_VIDEO_FRAME_PLANE_STRIDE(&frame, 0);
        for (unsigned x = 0; x < width; ++x)
            line[x] = y < margin || y >= height - margin
                ? 16 : (uint8_t)(48 + ((x / 32 + y / 8) % 17) * 9);
    }
    gst_video_frame_unmap(&frame);
    GST_BUFFER_PTS(buffer) = 0;
    GST_BUFFER_DURATION(buffer) = GST_SECOND / 30;
    GstCaps *caps = gst_video_info_to_caps(&info);
    int wide_margin_seen = 0;
    GstSample *decoded = run_pipeline(
        "appsrc name=input format=time ! x264enc pass=quant quantizer=0 tune=zerolatency "
        "! h264parse ! avdec_h264 ! video/x-raw,format=I420 "
        "! appsink name=output sync=false", caps, buffer, &wide_margin_seen);
    assert(wide_margin_seen == (width == 1280 && height == 720 && margin == 120));
    gst_caps_unref(caps);
    gst_buffer_unref(buffer);
    return decoded;
}

static void map_sample(GstSample *sample, GstVideoFrame *frame)
{
    GstVideoInfo info;
    assert(gst_video_info_from_caps(&info, gst_sample_get_caps(sample)));
    assert(GST_VIDEO_INFO_FORMAT(&info) == GST_VIDEO_FORMAT_I420);
    assert(gst_video_frame_map(frame, &info, gst_sample_get_buffer(sample), GST_MAP_READ));
}

static A90IlmResult observe(uint64_t lifetime, GstSample *sample)
{
    GstVideoFrame frame;
    map_sample(sample, &frame);
    const uint8_t *pixels = GST_VIDEO_FRAME_PLANE_DATA(&frame, 0);
    const uint8_t *base = frame.map[0].data;
    const ptrdiff_t offset = pixels - base;
    assert(offset >= 0 && (size_t)offset < frame.map[0].size);
    const int stride = GST_VIDEO_FRAME_PLANE_STRIDE(&frame, 0);
    assert(stride > 0);
    A90GeometryInput input = {0, 1280, 480, 30, 300,
        GST_VIDEO_FRAME_WIDTH(&frame), GST_VIDEO_FRAME_HEIGHT(&frame), 0};
    A90IlmResult result = a90_owner_observe_frame(lifetime, a90_owner_selection_token(),
        &input, pixels, frame.map[0].size - (size_t)offset, (size_t)stride, 1);
    gst_video_frame_unmap(&frame);
    return result;
}

static void render_and_check(GstSample *decoded, unsigned width, unsigned top)
{
    GstVideoFrame source, output;
    map_sample(decoded, &source);
    const A90Rect crop = live.surface_source;
    const A90Rect view = live.surface_destination;
    assert(crop.x + crop.width <= (unsigned)GST_VIDEO_FRAME_WIDTH(&source));
    assert(crop.y + crop.height <= (unsigned)GST_VIDEO_FRAME_HEIGHT(&source));
    assert(view.x == 0 && view.y == 0 && crop.width == view.width &&
           crop.height == view.height);
    assert(memcmp(&view, &live.layer_source, sizeof(view)) == 0 &&
           memcmp(&view, &live.layer_destination, sizeof(view)) == 0);
    char *pipeline = g_strdup_printf(
        "appsrc name=input format=time ! videocrop left=%u top=%u right=%u bottom=%u "
        "! compositor ! video/x-raw,format=I420,width=%u,height=%u "
        "! appsink name=output sync=false",
        crop.x, crop.y, GST_VIDEO_FRAME_WIDTH(&source) - crop.x - crop.width,
        GST_VIDEO_FRAME_HEIGHT(&source) - crop.y - crop.height, view.width, view.height);
    /* Playback starts at zero in the independent compositor pipeline. */
    GstBuffer *render_input = gst_buffer_copy(gst_sample_get_buffer(decoded));
    GST_BUFFER_PTS(render_input) = 0;
    GST_BUFFER_DTS(render_input) = GST_CLOCK_TIME_NONE;
    GstSample *rendered = run_pipeline(pipeline, gst_sample_get_caps(decoded), render_input, NULL);
    gst_buffer_unref(render_input);
    g_free(pipeline);
    map_sample(rendered, &output);
    assert(GST_VIDEO_FRAME_WIDTH(&output) == (int)width &&
           GST_VIDEO_FRAME_HEIGHT(&output) == 480);
    const uint8_t *src = GST_VIDEO_FRAME_PLANE_DATA(&source, 0);
    const uint8_t *dst = GST_VIDEO_FRAME_PLANE_DATA(&output, 0);
    const size_t src_stride = GST_VIDEO_FRAME_PLANE_STRIDE(&source, 0);
    const size_t dst_stride = GST_VIDEO_FRAME_PLANE_STRIDE(&output, 0);
    for (unsigned y = 0; y < 480; ++y) {
        const uint8_t *expected = src + (y + top) * src_stride;
        const uint8_t *actual = dst + y * dst_stride;
        if (memcmp(expected, actual, width) != 0) {
            unsigned x = 0;
            while (expected[x] == actual[x]) ++x;
            g_error("Rendered %ux480 pixel (%u,%u): expected luma %u, got %u",
                    width, x, y, expected[x], actual[x]);
        }
    }
    g_print("PASS %ux480 compositor output matches decoded luma rows %u through %u\n",
            width, top, top + 479);
    gst_video_frame_unmap(&output);
    gst_video_frame_unmap(&source);
    gst_sample_unref(rendered);
}

static void select_profile(A90ProjectionPush *producer, uint32_t id, unsigned profile)
{
    A90IlmResult result;
    uint64_t now = (uint64_t)g_get_monotonic_time() / 1000;
    assert(a90_push_select(producer, id, profile));
    assert(a90_owner_dispatch(now, 1000, &result) == 1 && result == A90_ILM_FACTORY);
    assert(a90_push_complete(producer, id, profile, 1));
    assert(a90_owner_dispatch(now, 1000, &result) == 1 && result == A90_ILM_FACTORY);
}

int main(int argc, char **argv)
{
    gst_init(&argc, &argv);
    gchar *version = gst_version_string();
    g_print("%s, x264enc -> h264parse -> avdec_h264 -> software compositor\n", version);
    g_free(version);
    live = pending = factory;
    int fd[2];
    assert(socketpair(AF_UNIX, SOCK_SEQPACKET, 0, fd) == 0);
    A90ProjectionPush producer = {.fd=fd[1], .pid=getpid(), .uid=getuid()};
    assert(a90_owner_surface_open(fd[0], getpid(), getuid(), 1) == A90_ILM_FACTORY);
    select_profile(&producer, 1, A90_PROFILE_WIDE);
    uint64_t wide_selection = a90_owner_selection_token();
    assert(a90_owner_sidebar_policy(1, wide_selection, 1, 0) == A90_SIDEBAR_FACTORY);
    GstSample *wrong = decode_pattern(1280, 720, 128);
    assert(!a90_decoded_buffer_has_wide_margins(gst_sample_get_caps(wrong),
                                               gst_sample_get_buffer(wrong)));
    assert(observe(1, wrong) == A90_ILM_REJECTED && commits == 0);
    assert(a90_owner_sidebar_policy(1, wide_selection, 1, 0) == A90_SIDEBAR_FACTORY);
    gst_sample_unref(wrong);
    g_print("PASS wrong margin rejected without a geometry commit\n");
    GstSample *wide = decode_pattern(1280, 720, 120);
    assert(a90_decoded_buffer_has_wide_margins(gst_sample_get_caps(wide),
                                              gst_sample_get_buffer(wide)));
    GstBuffer *cropped = gst_buffer_copy(gst_sample_get_buffer(wide));
    assert(gst_buffer_add_video_crop_meta(cropped));
    assert(!a90_decoded_buffer_has_wide_margins(gst_sample_get_caps(wide), cropped));
    gst_buffer_unref(cropped);
    assert(observe(1, wide) == A90_ILM_WIDE && commits == 1);
    render_and_check(wide, 1280, 120);
    assert(a90_owner_sidebar_policy(1, wide_selection, 1, 0) ==
           A90_SIDEBAR_HIDE_PROJECTION_PLACEHOLDER);
    assert(a90_owner_sidebar_policy(1, wide_selection, 0, 0) == A90_SIDEBAR_FACTORY);
    assert(a90_owner_sidebar_policy(1, wide_selection, 1, 1) == A90_SIDEBAR_FACTORY);
    assert(a90_owner_sidebar_policy(1, wide_selection, 1, 0) ==
           A90_SIDEBAR_HIDE_PROJECTION_PLACEHOLDER);

    A90IlmResult result;
    uint64_t now = (uint64_t)g_get_monotonic_time() / 1000;
    assert(a90_push_select(&producer, 2, A90_PROFILE_SMALL));
    assert(a90_owner_dispatch(now, 1000, &result) == 1 && result == A90_ILM_FACTORY);
    assert(a90_owner_sidebar_policy(1, wide_selection, 1, 0) == A90_SIDEBAR_FACTORY);
    assert(a90_push_complete(&producer, 2, A90_PROFILE_SMALL, 1));
    assert(a90_owner_dispatch(now, 1000, &result) == 1 && result == A90_ILM_FACTORY);
    assert(commits == 2 && memcmp(&live, &factory, sizeof(live)) == 0);
    GstSample *small = decode_pattern(800, 480, 0);
    assert(observe(1, small) == A90_ILM_FACTORY && commits == 2);
    render_and_check(small, 800, 0);
    assert(a90_owner_sidebar_policy(1, a90_owner_selection_token(), 1, 0) ==
           A90_SIDEBAR_FACTORY);
    gst_sample_unref(small);

    select_profile(&producer, 3, A90_PROFILE_WIDE);
    assert(observe(1, wide) == A90_ILM_WIDE && commits == 3);
    assert(a90_owner_sidebar_policy(1, wide_selection, 1, 0) == A90_SIDEBAR_FACTORY);
    assert(a90_owner_sidebar_policy(1, a90_owner_selection_token(), 1, 0) ==
           A90_SIDEBAR_HIDE_PROJECTION_PLACEHOLDER);
    gst_sample_unref(wide);
    a90_push_revoke(&producer);
    assert(a90_owner_dispatch((uint64_t)g_get_monotonic_time() / 1000,
                              1000, &result) == -1 && result == A90_ILM_FACTORY);
    assert(commits == 4 && memcmp(&live, &factory, sizeof(live)) == 0);
    assert(a90_owner_sidebar_policy(1, a90_owner_selection_token(), 1, 0) ==
           A90_SIDEBAR_FACTORY);
    g_print("PASS disconnect restores factory geometry\n");
    g_print("PASS sidebar policy follows admitted geometry, focus, interruption and fallback\n");
    return 0;
}
