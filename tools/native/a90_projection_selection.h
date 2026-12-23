#ifndef A90_PROJECTION_SELECTION_H
#define A90_PROJECTION_SELECTION_H
#include "a90_projection_request.h"

/* Producer notification, not worker acknowledgement. The desktop must
 * associate it with its current surface incarnation before admission.
 * Worker identity is independent of desktop request identity. */
#define A90_SELECTION_SIZE 12
static inline int a90_selection_encode(uint8_t *b,size_t n,
                                        uint32_t worker,unsigned profile)
{
    if (!b || n!=A90_SELECTION_SIZE || !worker ||
        (profile!=1 && profile!=2)) return 0;
    b[0]='A'; b[1]='9'; b[2]='S'; b[3]=1;
    for (unsigned i=0;i<4;i++) b[4+i]=(uint8_t)(worker>>(8*i));
    b[8]=(uint8_t)profile; b[9]=b[10]=b[11]=0;
    return 1;
}
static inline int a90_selection_decode(const uint8_t *b,size_t n,
                                        uint32_t *worker,unsigned *profile)
{
    if (!b || !worker || !profile || n!=A90_SELECTION_SIZE ||
        b[0]!='A' || b[1]!='9' || b[2]!='S' || b[3]!=1 ||
        (b[8]!=1 && b[8]!=2) || b[9] || b[10] || b[11]) return 0;
    uint32_t id=0;
    for (unsigned i=0;i<4;i++) id|=(uint32_t)b[4+i]<<(8*i);
    if (!id) return 0;
    *worker=id; *profile=b[8];
    return 1;
}
static inline int a90_selection_send(int fd,pid_t pid,uid_t uid,
                                     uint32_t worker,unsigned profile)
{
    uint8_t b[A90_SELECTION_SIZE];
    return a90_selection_encode(b,sizeof b,worker,profile) &&
        a90_ipc_peer(fd,pid,uid) &&
        send(fd,b,sizeof b,MSG_DONTWAIT|MSG_NOSIGNAL)==(ssize_t)sizeof b;
}

/* Positive observation from the registered streaming worker. It is scoped
 * to the worker's current selection and carries no frame pixels. */
static inline int a90_frame_notice_decode(uint8_t *packet, size_t length, uint32_t *id)
{
    if (!packet || length != A90_SELECTION_SIZE || packet[2] != 'F')
        return 0;
    packet[2] = 'S';
    unsigned profile;
    int ok = a90_selection_decode(packet, length, id, &profile) && profile == 2;
    packet[2] = 'F';
    return ok;
}
#endif
