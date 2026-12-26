/* Ring buffer for single bytes, for example between an interrupt and the main loop.
 *
 * All firmware demos of this repository use the same two files, so that the build
 * templates can be compared. A test checks that the copies stay equal. */
#ifndef RINGBUF_H
#define RINGBUF_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define RINGBUF_SIZE 8u

typedef struct {
    uint8_t data[RINGBUF_SIZE];
    size_t head;  /* index of the oldest byte */
    size_t count; /* number of bytes in the buffer */
} ringbuf_t;

void ringbuf_init(ringbuf_t *rb);

/* Adds a byte. Returns false and changes nothing if the buffer is full. */
bool ringbuf_push(ringbuf_t *rb, uint8_t value);

/* Takes the oldest byte. Returns false and leaves *value alone if the buffer is empty. */
bool ringbuf_pop(ringbuf_t *rb, uint8_t *value);

size_t ringbuf_count(const ringbuf_t *rb);

#ifdef __cplusplus
}
#endif

#endif
