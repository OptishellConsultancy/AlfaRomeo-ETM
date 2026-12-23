#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "a90_factory_bridge.h"
#include "a90_projection_push.h"
#ifdef A90_DECODED_IPC
#include "a90_projection_runtime.h"
#include <poll.h>
#endif

/* Startup/shutdown owner must serialize registration with factory callbacks.
 * Once installed, only serialized factory observers access the binding.
 * Successful registration transfers fd ownership. */
static A90ProjectionPush binding = {.fd=-1};

static int submit(uint32_t id,unsigned profile)
{
    return a90_push_select(&binding,id,profile);
}
static int complete(uint32_t id,unsigned profile,int applied)
{
    return a90_push_complete(&binding,id,profile,applied);
}
static void projection_revoke(void)
{
    a90_push_revoke(&binding);
}

#ifdef A90_DECODED_IPC
/* The factory path calls these with the producer lock held. Registration
 * probes the desktop before offering wide, and the first selection
 * reconnects if the intervening factory reset closed that probe. */
int a90_projection_prepare_runtime(void)
{
    if (geteuid() != A90_MEDIA_UID)
        return 0;
    if (binding.fd >= 0) {
        struct pollfd probe = {.fd = binding.fd};
        if (poll(&probe, 1, 0) == 0)
            return 1;
        a90_push_revoke(&binding);
    }
    struct ucred peer;
    int fd = a90_runtime_connect(A90_HMI_UID, &peer);
    if (fd < 0)
        return 0;
    binding = (A90ProjectionPush){.fd = fd, .pid = peer.pid, .uid = peer.uid};
    return 1;
}

int a90_projection_runtime_submit(uint32_t id, unsigned profile)
{
    return a90_projection_prepare_runtime() && submit(id, profile);
}

int a90_projection_runtime_complete(uint32_t id, unsigned profile, int applied)
{
    return complete(id, profile, applied);
}

void a90_projection_runtime_revoke(void)
{
    projection_revoke();
}
#endif

int a90_projection_publish_frame(uint32_t id)
{
    uint8_t packet[A90_SELECTION_SIZE];
    if (binding.fd < 0 || binding.pending || id != binding.last ||
        !a90_selection_encode(packet, sizeof packet, id, 2) ||
        !a90_ipc_peer(binding.fd, binding.pid, binding.uid))
        return 0;
    packet[2] = 'F';
    return send(binding.fd, packet, sizeof packet, MSG_DONTWAIT | MSG_NOSIGNAL) ==
        (ssize_t)sizeof packet;
}

int a90_projection_register(int fd,pid_t pid,uid_t uid)
{
    if (binding.fd>=0 || !a90_ipc_peer(fd,pid,uid)) return 0;
    A90ProjectionPush next={.fd=fd,.pid=pid,.uid=uid};
    binding=next;
    if (!a90_bridge_set_observers(submit,complete,projection_revoke)) {
        binding.fd=-1;
        return 0;
    }
    return 1;
}

int a90_projection_unregister(void)
{
    if (!a90_bridge_set_observers(0,0,0)) return 0;
    a90_push_revoke(&binding);
    return 1;
}
