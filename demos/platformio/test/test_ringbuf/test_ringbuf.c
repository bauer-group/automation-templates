#include <unity.h>

#include "ringbuf.h"

static ringbuf_t ring;

void setUp(void)
{
    ringbuf_init(&ring);
}

void tearDown(void)
{
}

static void test_starts_empty(void)
{
    uint8_t value;

    TEST_ASSERT_EQUAL_UINT(0, ringbuf_count(&ring));
    TEST_ASSERT_FALSE(ringbuf_pop(&ring, &value));
}

static void test_returns_the_oldest_byte_first(void)
{
    uint8_t value = 0;

    TEST_ASSERT_TRUE(ringbuf_push(&ring, 1));
    TEST_ASSERT_TRUE(ringbuf_push(&ring, 2));
    TEST_ASSERT_TRUE(ringbuf_pop(&ring, &value));
    TEST_ASSERT_EQUAL_UINT8(1, value);
    TEST_ASSERT_EQUAL_UINT(1, ringbuf_count(&ring));
}

static void test_refuses_a_byte_when_full(void)
{
    for (uint8_t value = 0; value < RINGBUF_SIZE; value++) {
        TEST_ASSERT_TRUE(ringbuf_push(&ring, value));
    }
    TEST_ASSERT_FALSE(ringbuf_push(&ring, 99));
    TEST_ASSERT_EQUAL_UINT(RINGBUF_SIZE, ringbuf_count(&ring));
}

static void test_continues_at_the_start_of_the_memory(void)
{
    uint8_t value = 0;

    for (uint8_t round = 0; round < 3 * RINGBUF_SIZE; round++) {
        TEST_ASSERT_TRUE(ringbuf_push(&ring, round));
        TEST_ASSERT_TRUE(ringbuf_pop(&ring, &value));
        TEST_ASSERT_EQUAL_UINT8(round, value);
    }
}

int main(void)
{
    UNITY_BEGIN();
    RUN_TEST(test_starts_empty);
    RUN_TEST(test_returns_the_oldest_byte_first);
    RUN_TEST(test_refuses_a_byte_when_full);
    RUN_TEST(test_continues_at_the_start_of_the_memory);
    return UNITY_END();
}
