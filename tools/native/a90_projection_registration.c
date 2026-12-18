#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "a90_factory_bridge.h"
#include "a90_projection_binding.h"

/* Startup/shutdown owner must serialize registration with factory callbacks.
 * Once installed, only serialized factory observers access the binding.
 * Successful registration transfers fd ownership. No automatic startup
 * hook is installed; the supervisor must provision the authenticated peer. */
static A90ProjectionBinding binding = {.fd=-1};

static int submit(uint32_t id,unsigned profile)
{
    return a90_binding_submit(&binding,id,profile);
}
static int complete(uint32_t id,unsigned profile,int applied)
{
    return a90_binding_complete(&binding,id,profile,applied);
}
static void revoke(void)
{
    a90_binding_close(&binding);
}

int a90_projection_register(int fd,pid_t pid,uid_t uid)
{
    if (binding.fd>=0 || !a90_ipc_peer(fd,pid,uid)) return 0;
    A90ProjectionBinding next={.fd=fd,.pid=pid,.uid=uid};
    binding=next;
    if (!a90_bridge_set_observers(submit,complete,revoke)) {
        binding.fd=-1;
        return 0;
    }
    return 1;
}

int a90_projection_unregister(void)
{
    if (!a90_bridge_set_observers(0,0,0)) return 0;
    a90_binding_close(&binding);
    return 1;
}
