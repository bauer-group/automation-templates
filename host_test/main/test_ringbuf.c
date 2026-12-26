#include <stdlib.h>

#include "ringbuf.h"
#include "unity.h"
#include "unity_test_runner.h"

TEST_CASE("the oldest byte comes out first", "[ringbuf]")
{
    ringbuf_t ring;
    uint8_t value = 0;

    ringbuf_init(&ring);
    TEST_ASSERT_TRUE(ringbuf_push(&ring, 1));
    TEST_ASSERT_TRUE(ringbuf_push(&ring, 2));
    TEST_ASSERT_TRUE(ringbuf_pop(&ring, &value));
    TEST_ASSERT_EQUAL_UINT8(1, value);
    TEST_ASSERT_EQUAL_UINT(1, ringbuf_count(&ring));
}

TEST_CASE("a full buffer refuses a byte", "[ringbuf]")
{
    ringbuf_t ring;

    ringbuf_init(&ring);
    for (unsigned i = 0; i < RINGBUF_SIZE; i++) {
        TEST_ASSERT_TRUE(ringbuf_push(&ring, (uint8_t)i));
    }
    TEST_ASSERT_FALSE(ringbuf_push(&ring, 9));
    TEST_ASSERT_EQUAL_UINT(RINGBUF_SIZE, ringbuf_count(&ring));
}

TEST_CASE("an empty buffer has nothing to give", "[ringbuf]")
{
    ringbuf_t ring;
    uint8_t value = 42;

    ringbuf_init(&ring);
    TEST_ASSERT_FALSE(ringbuf_pop(&ring, &value));
    TEST_ASSERT_EQUAL_UINT8(42, value);
}

TEST_CASE("the order survives the end of the array", "[ringbuf]")
{
    ringbuf_t ring;
    uint8_t value = 0;

    ringbuf_init(&ring);
    for (uint8_t i = 0; i < 3 * RINGBUF_SIZE; i++) {
        TEST_ASSERT_TRUE(ringbuf_push(&ring, i));
        TEST_ASSERT_TRUE(ringbuf_pop(&ring, &value));
        TEST_ASSERT_EQUAL_UINT8(i, value);
    }
}

void app_main(void)
{
    UNITY_BEGIN();
    unity_run_all_tests();
    /* Without exit() the program would keep running, as a firmware does. */
    exit(UNITY_END());
}
