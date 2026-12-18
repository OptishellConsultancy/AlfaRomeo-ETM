#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "a90_factory_bridge.h"
#include "a90_projection_push.h"

/* Startup/shutdown owner must serialize registration with factory callbacks.
 * Once installed, only serialized factory observers access the binding.
 * Successful registration transfers fd ownership. No automatic startup
 * hook is installed; the supervisor must provision the authenticated peer. */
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
