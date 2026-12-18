#ifndef A90_PROJECTION_ENDPOINT_H
#define A90_PROJECTION_ENDPOINT_H
#include "a90_projection_ipc.h"
#include <sys/un.h>
#include <sys/stat.h>
#include <string.h>
#include <fcntl.h>

/* Supervisor supplies an absolute socket path in a dedicated, trusted
 * directory owned by the service UID, mode 0700. Both peers must have
 * access to that directory. Never unlink a pre-existing endpoint.
 * Supervisor owns cleanup after listener and peers have stopped. */
static inline int a90_endpoint_address(const char *path, struct sockaddr_un *a)
{
    if (!path || path[0]!='/' || strlen(path)>=sizeof a->sun_path)
        return 0;
    memset(a,0,sizeof *a);
    a->sun_family=AF_UNIX;
    memcpy(a->sun_path,path,strlen(path)+1);
    return 1;
}
static inline int a90_endpoint_listen(const char *path)
{
    struct sockaddr_un a;
    if (!a90_endpoint_address(path,&a)) return -1;
    int fd=socket(AF_UNIX,SOCK_SEQPACKET|SOCK_CLOEXEC|SOCK_NONBLOCK,0);
    if (fd<0) return -1;
    if (bind(fd,(struct sockaddr *)&a,sizeof a)<0 ||
        listen(fd,1)<0) {
        int err=errno;
        close(fd);
        errno=err;
        return -1;
    }
    return fd;
}
static inline int a90_endpoint_accept(int listener, pid_t pid, uid_t uid)
{
    int fd=accept4(listener,0,0,SOCK_CLOEXEC|SOCK_NONBLOCK);
    if (fd<0) return -1;
    if (!a90_ipc_peer(fd,pid,uid)) {
        close(fd);
        errno=EACCES;
        return -1;
    }
    return fd;
}
/* Call during startup, not on the ILM owner event loop. */
static inline int a90_endpoint_connect(const char *path,pid_t pid,uid_t uid)
{
    struct sockaddr_un a;
    if (!a90_endpoint_address(path,&a)) return -1;
    int fd=socket(AF_UNIX,SOCK_SEQPACKET|SOCK_CLOEXEC,0);
    if (fd<0) return -1;
    if (connect(fd,(struct sockaddr *)&a,sizeof a)<0 ||
        !a90_ipc_peer(fd,pid,uid) ||
        fcntl(fd,F_SETFL,O_NONBLOCK)<0) {
        close(fd);
        return -1;
    }
    return fd;
}
#endif
