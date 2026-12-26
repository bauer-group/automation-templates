#include "ringbuf.h"

void ringbuf_init(ringbuf_t *rb)
{
    rb->head = 0;
    rb->count = 0;
}

bool ringbuf_push(ringbuf_t *rb, uint8_t value)
{
    if (rb->count >= RINGBUF_SIZE) {
        return false;
    }
    rb->data[(rb->head + rb->count) % RINGBUF_SIZE] = value;
    rb->count++;
    return true;
}

bool ringbuf_pop(ringbuf_t *rb, uint8_t *value)
{
    if (rb->count == 0) {
        return false;
    }
    *value = rb->data[rb->head];
    rb->head = (rb->head + 1) % RINGBUF_SIZE;
    rb->count--;
    return true;
}

size_t ringbuf_count(const ringbuf_t *rb)
{
    return rb->count;
}
