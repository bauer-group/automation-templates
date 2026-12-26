cmake_minimum_required(VERSION 3.22)
project(demo C ASM)

# The workflow passes the real version. The default is for a build on the own computer.
set(FIRMWARE_VERSION "0.0.0-dev" CACHE STRING "Version that the firmware reports")

# The preset host-tests has no toolchain file: then only the unit tests are built, for the PC
if(NOT CMAKE_CROSSCOMPILING)
  enable_testing()
  add_subdirectory(tests)
  return()
endif()

# HAL and CMSIS come from ST and Arm by tag instead of being copied into this repository.
# SOURCE_SUBDIR names a folder that does not exist, so that only the files are loaded.
# A project of CubeMX has them in Drivers/ and needs nothing of this.
include(FetchContent)
FetchContent_Declare(hal
  GIT_REPOSITORY https://github.com/STMicroelectronics/stm32f4xx-hal-driver.git
  GIT_TAG v1.8.6 GIT_SHALLOW TRUE SOURCE_SUBDIR none)
FetchContent_Declare(device
  GIT_REPOSITORY https://github.com/STMicroelectronics/cmsis-device-f4.git
  GIT_TAG v2.6.12 GIT_SHALLOW TRUE SOURCE_SUBDIR none)
FetchContent_Declare(cmsis
  GIT_REPOSITORY https://github.com/ARM-software/CMSIS_6.git
  GIT_TAG v6.4.0 GIT_SHALLOW TRUE SOURCE_SUBDIR none)
FetchContent_MakeAvailable(hal device cmsis)

add_library(drivers OBJECT
  ${device_SOURCE_DIR}/Source/Templates/gcc/startup_stm32f407xx.s
  ${device_SOURCE_DIR}/Source/Templates/system_stm32f4xx.c
  ${hal_SOURCE_DIR}/Src/stm32f4xx_hal.c
  ${hal_SOURCE_DIR}/Src/stm32f4xx_hal_cortex.c
  ${hal_SOURCE_DIR}/Src/stm32f4xx_hal_dma.c
  ${hal_SOURCE_DIR}/Src/stm32f4xx_hal_gpio.c
  ${hal_SOURCE_DIR}/Src/stm32f4xx_hal_rcc.c
  ${hal_SOURCE_DIR}/Src/stm32f4xx_hal_uart.c)
target_compile_definitions(drivers PUBLIC STM32F407xx USE_HAL_DRIVER)
target_include_directories(drivers PUBLIC
  Core/Inc
  ${hal_SOURCE_DIR}/Inc
  ${device_SOURCE_DIR}/Include
  ${cmsis_SOURCE_DIR}/CMSIS/Core/Include)

add_executable(demo
  Core/Src/main.c
  Lib/ringbuf.c)
target_include_directories(demo PRIVATE Lib)
# Only for the file that uses it: a new version then recompiles one file and not all of them
set_source_files_properties(Core/Src/main.c PROPERTIES
  COMPILE_DEFINITIONS FIRMWARE_VERSION="${FIRMWARE_VERSION}")
target_link_libraries(demo PRIVATE drivers)

# The map file is where the template reads the memory regions from
target_link_options(demo PRIVATE
  -T${CMAKE_SOURCE_DIR}/STM32F407VGTX_FLASH.ld
  -Wl,-Map=demo.map)
set_target_properties(demo PROPERTIES LINK_DEPENDS ${CMAKE_SOURCE_DIR}/STM32F407VGTX_FLASH.ld)
