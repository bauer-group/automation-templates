#include <zephyr/ztest.h>

#include "ringbuf.h"

static ringbuf_t ring;

static void before(void *fixture)
{
    ARG_UNUSED(fixture);
    ringbuf_init(&ring);
}

ZTEST_SUITE(ringbuf, NULL, NULL, before, NULL, NULL);

ZTEST(ringbuf, test_returns_bytes_in_order)
{
    uint8_t value = 0;

    zassert_true(ringbuf_push(&ring, 1));
    zassert_true(ringbuf_push(&ring, 2));
    zassert_true(ringbuf_pop(&ring, &value));
    zassert_equal(value, 1);
    zassert_true(ringbuf_pop(&ring, &value));
    zassert_equal(value, 2);
}

ZTEST(ringbuf, test_refuses_a_byte_when_full)
{
    for (uint8_t value = 0; value < RINGBUF_SIZE; value++) {
        zassert_true(ringbuf_push(&ring, value));
    }

    zassert_false(ringbuf_push(&ring, 99), "a full buffer accepted another byte");
    zassert_equal(ringbuf_count(&ring), RINGBUF_SIZE);
}

ZTEST(ringbuf, test_refuses_to_read_when_empty)
{
    uint8_t value = 0;

    zassert_false(ringbuf_pop(&ring, &value));
    zassert_equal(ringbuf_count(&ring), 0);
}
