/*
 * Demo for the ESP32 template: fills a ring buffer and reports the result.
 *
 * test_boot.py waits for the first two lines. All firmware demos print them.
 */
#include <stdio.h>

#include "cJSON.h"
#include "esp_app_desc.h"
#include "esp_ota_ops.h"
#include "ringbuf.h"

/* Prints the state as JSON, for example for a program that collects logs. */
static void print_status(const esp_app_desc_t *app, const ringbuf_t *ring)
{
    cJSON *status = cJSON_CreateObject();
    cJSON_AddStringToObject(status, "project", app->project_name);
    cJSON_AddStringToObject(status, "idf", app->idf_ver);
    cJSON_AddNumberToObject(status, "count", (double)ringbuf_count(ring));

    char *text = cJSON_PrintUnformatted(status);
    if (text != NULL) {
        printf("status %s\n", text);
        cJSON_free(text);
    }
    cJSON_Delete(status);
}

void app_main(void)
{
    /* The workflow passes the version to ESP-IDF, which stores it in every app. */
    const esp_app_desc_t *app = esp_app_get_description();

    ringbuf_t ring;
    ringbuf_init(&ring);
    for (uint8_t value = 0; value < 5; value++) {
        ringbuf_push(&ring, value);
    }

    printf("demo %s\n", app->version);
    printf("DEMO_READY count=%u\n", (unsigned)ringbuf_count(&ring));
    print_status(app, &ring);

    /*
     * After an update over the air the new app has to confirm that it works.
     * Otherwise the bootloader starts the old one again (CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE).
     */
    ESP_ERROR_CHECK(esp_ota_mark_app_valid_cancel_rollback());
}
