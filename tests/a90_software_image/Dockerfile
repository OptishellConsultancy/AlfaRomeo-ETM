FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libc6-dev pkg-config libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev \
    gstreamer1.0-libav gstreamer1.0-plugins-base gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /test
COPY tests/a90_software_image/a90_software_projection.c .
COPY tools/native/*.h native/
COPY tools/native/a90_projection_desktop_owner.c tools/native/a90_frame_margin.c \
     tools/native/a90_decoded_buffer.c tools/native/a90_ilm_geometry.c tools/native/a90_ilm_session.c native/
RUN gcc -D_GNU_SOURCE -std=c11 -O2 -Wall -Wextra -Werror -I native \
    a90_software_projection.c native/a90_frame_margin.c native/a90_ilm_geometry.c \
    native/a90_decoded_buffer.c native/a90_ilm_session.c -o /usr/local/bin/a90-software-projection \
    $(pkg-config --cflags --libs gstreamer-app-1.0 gstreamer-video-1.0)
ENV GST_REGISTRY=/tmp/a90-gstreamer-registry.bin
ENTRYPOINT ["/usr/local/bin/a90-software-projection"]
