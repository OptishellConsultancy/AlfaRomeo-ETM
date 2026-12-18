#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "a90_projection_desktop.h"

/* Called exclusively on the existing desktop ILM owner thread.
 * No independent ILM connection or background thread is created. */
static A90ProjectionDesktop owner={.fd=-1};

A90IlmResult a90_owner_surface_open(int fd,pid_t pid,uid_t uid,uint64_t lifetime)
{
    return a90_desktop_open(&owner,fd,pid,uid,lifetime);
}
int a90_owner_selection(uint32_t profile,uint64_t now,uint64_t budget,
                        A90IlmResult *result)
{
    return a90_desktop_select(&owner,profile,now,budget,result);
}
int a90_owner_dispatch(uint64_t now,A90IlmResult *result)
{
    return a90_desktop_step(&owner,now,result);
}
A90IlmResult a90_owner_observe(uint64_t lifetime,uint64_t selection,
                              const A90GeometryInput *input)
{
    return a90_desktop_pixels(&owner,lifetime,selection,input);
}
A90IlmResult a90_owner_surface_close(void)
{
    return a90_desktop_close(&owner);
}
int a90_owner_poll_fd(void)
{
    return owner.fd;
}
uint64_t a90_owner_selection_token(void)
{
    return owner.events.session.selection;
}
