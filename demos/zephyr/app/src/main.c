#include <zephyr/app_version.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>

#include "ringbuf.h"

int main(void)
{
    ringbuf_t ring;

    /* APP_VERSION_STRING comes from the file VERSION, which the workflow writes before the build. */
    printk("demo %s\n", APP_VERSION_STRING);

    ringbuf_init(&ring);
    for (uint8_t value = 0; value < 5; value++) {
        (void)ringbuf_push(&ring, value);
    }

    /* The simulation test waits for this line. */
    printk("DEMO_READY count=%u\n", (unsigned int)ringbuf_count(&ring));

    return 0;
}
