#include <stdio.h>

#include "esp_app_desc.h"

#include "ringbuf.h"

void app_main(void)
{
    static ringbuf_t ring;

    ringbuf_init(&ring);
    for (uint8_t value = 0; value < 5; value++) {
        ringbuf_push(&ring, value);
    }

    printf("demo %s\n", esp_app_get_description()->version);
    printf("DEMO_READY count=%u\n", (unsigned)ringbuf_count(&ring));
}
