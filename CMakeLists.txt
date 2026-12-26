cmake_minimum_required(VERSION 3.22)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

# Builds only what main needs. Without this line, every component of ESP-IDF is compiled.
idf_build_set_property(MINIMAL_BUILD ON)

# No set(IDF_TARGET ...) and no set(PROJECT_VER ...) here: the chip and the version come from the workflow.
project(demo_esp32)
