# A90 fullscreen companion — ARM cross-compilation
#
# Prerequisites: arm-linux-gnueabihf-gcc (Ubuntu: apt install gcc-arm-linux-gnueabihf)
# Build:         make            (ARM shared library)
# Clean:         make clean
#
# The .so is loaded via LD_PRELOAD into the desktop manager process.
# Target: ARM Cortex-A (i.MX, armv7-a, hard-float, Thumb-2).
# ILM symbols resolve in the desktop manager. The Android Auto stream worker
# is built separately with build_a90_factory_bridge.py for the bcm_aap process.

CROSS_COMPILE ?= arm-linux-gnueabihf-
CC      = $(CROSS_COMPILE)gcc
STRIP   = $(CROSS_COMPILE)strip

CFLAGS  = -march=armv7-a -mfpu=neon -mfloat-abi=hard -mthumb \
          -O2 -Wall -Wextra -Werror=implicit-function-declaration \
          -fPIC -DA90_INTERPOSE -D_GNU_SOURCE \
          -D_TIME_BITS=32 -D_FILE_OFFSET_BITS=32 \
          -fvisibility=hidden
LDFLAGS = -shared -Wl,-soname,liba90_fullscreen.so.1 \
          -Wl,--no-undefined-version
LIBS    = -ldl -lpthread

SRCDIR  = .
BUILDDIR = ../../build/arm

SOURCES = \
    $(SRCDIR)/a90_desktop_receive_adapter.c \
    $(SRCDIR)/a90_desktop_receive_wait.c \
    $(SRCDIR)/a90_ilm_geometry.c \
    $(SRCDIR)/a90_ilm_session.c \
    $(SRCDIR)/a90_projection_desktop_owner.c \
    $(SRCDIR)/a90_sidebar_status.c \
    $(SRCDIR)/a90_frame_margin.c \
    $(SRCDIR)/a90_sha256.c

OBJECTS = $(patsubst $(SRCDIR)/%.c,$(BUILDDIR)/%.o,$(SOURCES))

all: $(BUILDDIR)/liba90_fullscreen.so.1

HOST_CC ?= cc
performance-replay: ../../build/host/a90_gme_replay

../../build/host/a90_gme_replay: ../verification/a90_gme_replay.c a90_gme_performance.c \
                              a90_sidebar_status.c a90_sidebar_status.h \
                              a90_gme_performance.h a90_performance_sample.h a90_performance_decode.h
	mkdir -p $(@D)
	$(HOST_CC) -std=c11 -O2 -Wall -Wextra -Werror -I. -o $@ $(filter %.c,$^)

gyro-replay: ../../build/host/a90_gyro_replay

../../build/host/a90_gyro_replay: ../verification/a90_gyro_replay.c a90_gyro_native.c \
                               a90_sidebar_status.c a90_sidebar_status.h \
                               a90_gyro_native.h a90_performance_sample.h a90_performance_decode.h
	mkdir -p $(@D)
	$(HOST_CC) -std=c11 -O2 -Wall -Wextra -Werror -I. -o $@ $(filter %.c,$^)

$(BUILDDIR)/liba90_fullscreen.so.1: $(OBJECTS) Makefile
	$(CC) $(LDFLAGS) -o $@ $(OBJECTS) $(LIBS)
	$(CROSS_COMPILE)nm -D --undefined-only $@ | awk '$$NF ~ /^(gst_|g_async_queue_|h264Streaming|_ZN14h264_streaming)/ { print "Unexpected desktop import: " $$NF; failed = 1 } END { exit failed }'
	$(STRIP) --strip-unneeded $@
	@echo "Built: $@"

$(BUILDDIR)/%.o: $(SRCDIR)/%.c | $(BUILDDIR)
	$(CC) $(CFLAGS) -MMD -MP -I$(SRCDIR) -c -o $@ $<

$(BUILDDIR):
	mkdir -p $@

clean:
	rm -rf $(BUILDDIR)

# Show which symbols the .so exports (interposition + diagnostics)
symbols: $(BUILDDIR)/liba90_fullscreen.so.1
	$(CROSS_COMPILE)nm -D --defined-only $< | grep -v ' [a-z] '

-include $(OBJECTS:.o=.d)

.DELETE_ON_ERROR:
.PHONY: all clean symbols performance-replay gyro-replay
