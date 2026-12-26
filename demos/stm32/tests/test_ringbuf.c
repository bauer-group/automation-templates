#include "ringbuf.h"
#include "unity.h"

static ringbuf_t rb;

void setUp(void)
{
    ringbuf_init(&rb);
}

void tearDown(void)
{
}

static void test_keeps_the_order(void)
{
    uint8_t value = 0;
    TEST_ASSERT_TRUE(ringbuf_push(&rb, 1));
    TEST_ASSERT_TRUE(ringbuf_push(&rb, 2));

    TEST_ASSERT_TRUE(ringbuf_pop(&rb, &value));
    TEST_ASSERT_EQUAL_UINT8(1, value);
    TEST_ASSERT_TRUE(ringbuf_pop(&rb, &value));
    TEST_ASSERT_EQUAL_UINT8(2, value);
}

static void test_refuses_a_byte_when_full(void)
{
    for (unsigned i = 0; i < RINGBUF_SIZE; i++) {
        TEST_ASSERT_TRUE(ringbuf_push(&rb, (uint8_t)i));
    }
    TEST_ASSERT_FALSE(ringbuf_push(&rb, 99));
    TEST_ASSERT_EQUAL_UINT32(RINGBUF_SIZE, ringbuf_count(&rb));
}

/* Reading from an empty buffer has no test on purpose: the coverage report of the demo
 * needs a gap, otherwise a coverage-minimum of 100 could not be shown to fail. */

int main(void)
{
    UNITY_BEGIN();
    RUN_TEST(test_keeps_the_order);
    RUN_TEST(test_refuses_a_byte_when_full);
    return UNITY_END();
}
