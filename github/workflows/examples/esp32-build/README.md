# 📟 ESP32 Build Examples

Examples for [`esp32-build.yml`](../../../../.github/workflows/esp32-build.yml), the template for ESP-IDF projects.

| File | Shows |
| --- | --- |
| [`basic.yml`](basic.yml) | One chip, one configuration, nothing else |
| [`full.yml`](full.yml) | Two chips, two configurations, host tests, simulator, size limit; a tag signs and makes the release |

Copy a file to `.github/workflows/` of your repository and change the names in it.

* All inputs, signing step by step, and error messages: [ESP32 Build](../../../../docs/workflows/esp32-build.md)
* A complete project that is built with this template on every change of it:
  [`demos/esp32`](../../../../demos/esp32/), called by
  [`demo-esp32.yml`](../../../../.github/workflows/demo-esp32.yml)
* Attach the files to a release without a signature, or with semantic-release: [firmware release examples](../firmware-release/README.md)
