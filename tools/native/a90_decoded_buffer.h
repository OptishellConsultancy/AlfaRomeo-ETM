#ifndef A90_DECODED_BUFFER_H
#define A90_DECODED_BUFFER_H

#include <stdint.h>

/* Borrowed GStreamer 1.x caps and buffer from the sink pad, on the same
 * streaming callback. The result applies only to this decoded buffer. */
int a90_decoded_buffer_has_wide_margins(const void *caps, void *buffer);

/* The probe only observes buffers. It leaves the dataflow untouched and
 * lives with the sink pad. begin/finish run on the streaming thread. */
int a90_watch_decoded_sink(void *sink, uint32_t (*begin)(void *),
                           void (*finish)(void *, uint32_t));

#endif
