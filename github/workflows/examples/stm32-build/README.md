# 🔌 STM32 Build Examples

| File | What it shows |
| --- | --- |
| [basic.yml](basic.yml) | One preset, one input. Start here |
| [full.yml](full.yml) | Two presets, unit tests with coverage, boot test in the simulator, size budget, project in a subdirectory |

Copy a file to `.github/workflows/` of your repository and set `toolchain-version` to the compiler you use.

- What the project needs, all inputs, error messages: [STM32 Build](../../../../docs/workflows/stm32-build.md)
- A project that these calls build: [demos/stm32](../../../../demos/stm32)
- Attach the files to a release: [firmware release examples](../firmware-release/README.md)
