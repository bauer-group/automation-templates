cmake_minimum_required(VERSION 3.28)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(ringbuf_test LANGUAGES C)

target_include_directories(app PRIVATE ../../lib)
target_sources(app PRIVATE src/main.c ../../lib/ringbuf.c)
