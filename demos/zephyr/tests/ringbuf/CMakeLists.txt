cmake_minimum_required(VERSION 3.28)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(ringbuf_test LANGUAGES C)

# Twister leaves every path that contains /tests/ out of the coverage, so there must be no
# "tests/ringbuf/../../lib" in the path of the tested file
file(REAL_PATH ../../lib LIB)
target_include_directories(app PRIVATE ${LIB})
target_sources(app PRIVATE src/main.c ${LIB}/ringbuf.c)
