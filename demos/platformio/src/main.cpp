#include <Arduino.h>

#include "ringbuf.h"

// The template sets this macro. The fallback is for builds on your own computer.
#ifndef FIRMWARE_VERSION
#define FIRMWARE_VERSION "0.0.0-local"
#endif

static ringbuf_t ring;

void setup()
{
    Serial.begin(115200);

    ringbuf_init(&ring);
    for (uint8_t value = 0; value < 5; value++) {
        ringbuf_push(&ring, value);
    }

    // The template searches the finished firmware for the version, so it has to be used somewhere
    Serial.println(F("demo " FIRMWARE_VERSION));
    Serial.print(F("DEMO_READY count="));
    Serial.println(static_cast<unsigned>(ringbuf_count(&ring)));
}

void loop()
{
    delay(1000);
}
