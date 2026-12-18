#ifndef A90_PROJECTION_WIRE_H
#define A90_PROJECTION_WIRE_H
#include <stdint.h>
#include <stddef.h>

enum { A90_PROJECTION_WIRE_SIZE = 28 };
typedef struct {
    uint64_t lifetime, selection;
    uint32_t request;
    unsigned applied;
} A90ProjectionCompletion;

/* Explicit little-endian encoding, independent of native ABI padding.
 * Transport must authenticate the peer before decoding. */
static inline int a90_projection_encode(uint8_t *p, size_t n,
                                        const A90ProjectionCompletion *c)
{
    if (!p || !c || n != A90_PROJECTION_WIRE_SIZE ||
        !c->lifetime || !c->selection || !c->request || c->applied > 1)
        return 0;
    p[0]='A'; p[1]='9'; p[2]='P'; p[3]=1;
    for (unsigned i=0;i<8;i++) {
        p[4+i]=(uint8_t)(c->lifetime>>(8*i));
        p[12+i]=(uint8_t)(c->selection>>(8*i));
    }
    for (unsigned i=0;i<4;i++) p[20+i]=(uint8_t)(c->request>>(8*i));
    p[24]=(uint8_t)c->applied;
    p[25]=p[26]=p[27]=0;
    return 1;
}

static inline int a90_projection_decode(const uint8_t *p, size_t n,
                                        A90ProjectionCompletion *out)
{
    if (!p || !out || n != A90_PROJECTION_WIRE_SIZE ||
        p[0]!='A' || p[1]!='9' || p[2]!='P' || p[3]!=1 ||
        p[24]>1 || p[25] || p[26] || p[27]) return 0;
    A90ProjectionCompletion c={0,0,0,0};
    for (unsigned i=0;i<8;i++) {
        c.lifetime |= (uint64_t)p[4+i]<<(8*i);
        c.selection |= (uint64_t)p[12+i]<<(8*i);
    }
    for (unsigned i=0;i<4;i++) c.request |= (uint32_t)p[20+i]<<(8*i);
    c.applied=p[24];
    if (!c.lifetime || !c.selection || !c.request) return 0;
    *out=c;
    return 1;
}
#endif
