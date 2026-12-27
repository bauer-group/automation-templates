# ⚡ Zephyr Build Examples

Examples for [`zephyr-build.yml`](../../../../.github/workflows/zephyr-build.yml), the template for Zephyr applications.

| File | Shows |
| --- | --- |
| [`basic.yml`](basic.yml) | One board, one configuration, nothing else |
| [`mcuboot-signed.yml`](mcuboot-signed.yml) | Bootloader MCUboot, unit tests, simulator, size limit; a tag signs and makes the release |

Copy a file to `.github/workflows/` of your repository and change the names in it.

* All inputs, signing step by step, and error messages: [Zephyr Build](../../../../docs/workflows/zephyr-build.md)
* A complete project that is built with this template on every change of it:
  [`demos/zephyr`](../../../../demos/zephyr/), called by
  [`demo-zephyr.yml`](../../../../.github/workflows/demo-zephyr.yml)
* Attach the files to a release without a signature, or with semantic-release: [firmware release examples](../firmware-release/README.md)
