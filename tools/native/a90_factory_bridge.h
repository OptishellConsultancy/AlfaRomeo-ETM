#ifndef A90_FACTORY_BRIDGE_H
#define A90_FACTORY_BRIDGE_H
#include <stdint.h>

/* Offline companion. These five entry points replace only the corresponding
 * imports of the hash-verified A90 streaming library. */
int a90_factory_link_filtered(void *source, void *parser, void *caps);
void *a90_factory_queue_pop(void *queue);
void *a90_factory_queue_try_pop(void *queue);
void a90_factory_queue_push(void *queue, void *ticket);
void a90_factory_object_unref(void *object);

/* One in-flight request. Zero means admission refused. Acknowledgement must
 * be collected before playback. Pending=0, applied=1, rejected=-1,
 * unknown/already collected=-2. The caller must not wait on the worker. */
uint32_t a90_bridge_submit(unsigned profile);
int a90_bridge_take(uint32_t id);

#endif
