#ifndef A90_PROJECTION_RUNTIME_H
#define A90_PROJECTION_RUNTIME_H

#include "a90_projection_ipc.h"
#include <sys/un.h>
#include <string.h>

/* Exact A90 service identities: HMI_BL_DesktopManager=hmi, aap=media.
 * The Linux abstract endpoint disappears with the desktop process. Both
 * sides check kernel credentials before accepting any data. */
enum { A90_HMI_UID = 2004, A90_MEDIA_UID = 2017 };
#define A90_PROJECTION_ENDPOINT "\0a90.projection.v1"

static inline socklen_t a90_runtime_address(struct sockaddr_un *address)
{
    *address = (struct sockaddr_un){.sun_family = AF_UNIX};
    memcpy(address->sun_path, A90_PROJECTION_ENDPOINT, sizeof A90_PROJECTION_ENDPOINT - 1);
    return offsetof(struct sockaddr_un, sun_path) + sizeof A90_PROJECTION_ENDPOINT - 1;
}

static inline int a90_runtime_listen(void)
{
    struct sockaddr_un address;
    socklen_t length = a90_runtime_address(&address);
    int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0)
        return -1;
    if (bind(fd, (struct sockaddr *)&address, length) == 0 && listen(fd, 4) == 0)
        return fd;
    close(fd);
    return -1;
}

static inline int a90_runtime_authorize(int fd, uid_t uid, struct ucred *peer)
{
    if (fd < 0)
        return -1;
    if (a90_ipc_credentials(fd, peer) && peer->uid == uid)
        return fd;
    close(fd);
    return -1;
}

static inline int a90_runtime_accept(int listener, uid_t uid, struct ucred *peer)
{
    int fd = accept4(listener, NULL, NULL, SOCK_NONBLOCK | SOCK_CLOEXEC);
    return a90_runtime_authorize(fd, uid, peer);
}

static inline int a90_runtime_connect(uid_t uid, struct ucred *peer)
{
    struct sockaddr_un address;
    socklen_t length = a90_runtime_address(&address);
    int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0)
        return -1;
    if (connect(fd, (struct sockaddr *)&address, length) != 0) {
        close(fd);
        return -1;
    }
    return a90_runtime_authorize(fd, uid, peer);
}

#endif
