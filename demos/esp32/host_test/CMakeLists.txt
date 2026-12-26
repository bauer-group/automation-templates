# Unit tests for the PC (ESP-IDF target "linux"). Only code without hardware can be tested here.
cmake_minimum_required(VERSION 3.22)

set(EXTRA_COMPONENT_DIRS "../components")
set(COMPONENTS main)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(host_test)
