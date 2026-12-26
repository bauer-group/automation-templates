/*
 * A small ring buffer for bytes.
 *
 * It is pure logic without any hardware, so the unit tests can run on a PC.
 * The same two files are in every firmware demo, so that the demos can be
 * compared directly.
 */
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
    size_t head;  /* position of the oldest byte */
    size_t count; /* number of bytes in the buffer */
} ringbuf_t;

void ringbuf_init(ringbuf_t *ring);

/* Appends a byte. Returns false, and changes nothing, if the buffer is full. */
bool ringbuf_push(ringbuf_t *ring, uint8_t value);

/* Removes the oldest byte. Returns false, and changes nothing, if the buffer is empty. */
bool ringbuf_pop(ringbuf_t *ring, uint8_t *value);

size_t ringbuf_count(const ringbuf_t *ring);

#ifdef __cplusplus
}
#endif

#endif
