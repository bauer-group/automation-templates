#include "ringbuf.h"

void ringbuf_init(ringbuf_t *ring)
{
    ring->head = 0;
    ring->count = 0;
}

bool ringbuf_push(ringbuf_t *ring, uint8_t value)
{
    if (ring->count >= RINGBUF_SIZE) {
        return false;
    }
    ring->data[(ring->head + ring->count) % RINGBUF_SIZE] = value;
    ring->count++;
    return true;
}

bool ringbuf_pop(ringbuf_t *ring, uint8_t *value)
{
    if (ring->count == 0) {
        return false;
    }
    *value = ring->data[ring->head];
    ring->head = (ring->head + 1) % RINGBUF_SIZE;
    ring->count--;
    return true;
}

size_t ringbuf_count(const ringbuf_t *ring)
{
    return ring->count;
}
