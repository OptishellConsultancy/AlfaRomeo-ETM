#ifndef A90_PROJECTION_IPC_H
#define A90_PROJECTION_IPC_H
/* Linux owner-thread adapter. Compile with -D_GNU_SOURCE.
 * Caller provisions a private AF_UNIX SOCK_SEQPACKET endpoint and obtains
 * expected PID/UID from trusted process supervision, never from a message.
 * No factory process injection or endpoint provisioning is performed here. */
#include <sys/socket.h>
#include <sys/types.h>
#include <unistd.h>
#include <errno.h>
#include "a90_projection_wire.h"
#include "a90_projection_ack.h"

static inline int a90_ipc_credentials(int fd, struct ucred *cred)
{
    socklen_t n = sizeof *cred;
    int type;
    socklen_t t = sizeof type;
    struct sockaddr_storage addr;
    socklen_t a = sizeof addr;
    return getsockopt(fd,SOL_SOCKET,SO_TYPE,&type,&t)==0 &&
        type==SOCK_SEQPACKET &&
        getsockname(fd,(struct sockaddr *)&addr,&a)==0 &&
        addr.ss_family==AF_UNIX &&
        getsockopt(fd,SOL_SOCKET,SO_PEERCRED,cred,&n)==0 &&
        n==sizeof *cred && cred->pid > 0;
}

static inline int a90_ipc_peer(int fd, pid_t pid, uid_t uid)
{
    struct ucred cred;
    return pid > 0 && a90_ipc_credentials(fd, &cred) &&
        cred.pid == pid && cred.uid == uid;
}

static inline A90IlmResult a90_ipc_disconnect(A90IlmEvents *e,
                                               A90ProjectionAck *pending)
{
    if (pending) pending->request=0;
    if (!e) return A90_ILM_REJECTED;
    if (!e->session.active && !e->closing) return A90_ILM_FACTORY;
    return a90_events_close(e,e->lifetime);
}

/* Return 0 for would-block, 1 for processed packet, -1 for channel failure.
 * On failure caller closes fd and retries rollback on the live ILM owner
 * if result is ROLLBACK_PENDING. Timeout uses the same disconnect path.
 * Socket must be exclusively owned by the authenticated producer. */
static inline int a90_ipc_receive(int fd, pid_t pid, uid_t uid,
    A90IlmEvents *e, A90ProjectionAck *pending, A90IlmResult *result)
{
    uint8_t p[A90_PROJECTION_WIRE_SIZE];
    A90ProjectionCompletion c;
    if (!result) return -1;
    if (!e || !pending || !a90_ipc_peer(fd,pid,uid)) goto fail;
    ssize_t n=recv(fd,p,sizeof p,MSG_DONTWAIT|MSG_TRUNC);
    if (n<0 && (errno==EAGAIN || errno==EWOULDBLOCK || errno==EINTR))
        return 0;
    if (n!=(ssize_t)sizeof p || !a90_projection_decode(p,sizeof p,&c))
        goto fail;
    *result=a90_projection_complete(e,pending,c.lifetime,c.selection,
                                    c.request,(int)c.applied);
    return 1;
fail:
    *result=a90_ipc_disconnect(e,pending);
    return -1;
}

static inline int a90_ipc_send(int fd, pid_t pid, uid_t uid,
                               const A90ProjectionCompletion *c)
{
    uint8_t p[A90_PROJECTION_WIRE_SIZE];
    if (!a90_ipc_peer(fd,pid,uid) || !a90_projection_encode(p,sizeof p,c))
        return 0;
    return send(fd,p,sizeof p,MSG_DONTWAIT|MSG_NOSIGNAL)==(ssize_t)sizeof p;
}
#endif
