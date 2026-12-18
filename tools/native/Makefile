# A90 fullscreen companion — ARM cross-compilation
#
# Prerequisites: arm-linux-gnueabihf-gcc (Ubuntu: apt install gcc-arm-linux-gnueabihf)
# Build:         make            (ARM shared library)
# Clean:         make clean
#
# The .so is loaded via LD_PRELOAD into the desktop manager process.
# Target: ARM Cortex-A (i.MX, armv7-a, hard-float, Thumb-2).
# GStreamer, GLib, ILM and factory libraries are NOT linked at build
# time — their symbols resolve at load time on the target.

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
    $(SRCDIR)/a90_companion.c \
    $(SRCDIR)/a90_desktop_receive_adapter.c \
    $(SRCDIR)/a90_desktop_receive_wait.c \
    $(SRCDIR)/a90_factory_bridge.c \
    $(SRCDIR)/a90_ilm_geometry.c \
    $(SRCDIR)/a90_ilm_session.c \
    $(SRCDIR)/a90_stream_reconfigure.c \
    $(SRCDIR)/a90_projection_registration.c \
    $(SRCDIR)/a90_projection_desktop_owner.c \
    $(SRCDIR)/a90_frame_margin.c \
    $(SRCDIR)/a90_sha256.c

OBJECTS = $(patsubst $(SRCDIR)/%.c,$(BUILDDIR)/%.o,$(SOURCES))

all: $(BUILDDIR)/liba90_fullscreen.so.1

$(BUILDDIR)/liba90_fullscreen.so.1: $(OBJECTS)
	$(CC) $(LDFLAGS) -o $@ $^ $(LIBS)
	$(STRIP) --strip-unneeded $@
	@echo "Built: $@"

$(BUILDDIR)/%.o: $(SRCDIR)/%.c | $(BUILDDIR)
	$(CC) $(CFLAGS) -I$(SRCDIR) -c -o $@ $<

$(BUILDDIR):
	mkdir -p $@

clean:
	rm -rf $(BUILDDIR)

# Show which symbols the .so exports (interposition + diagnostics)
symbols: $(BUILDDIR)/liba90_fullscreen.so.1
	$(CROSS_COMPILE)nm -D --defined-only $< | grep -v ' [a-z] '

.PHONY: all clean symbols
