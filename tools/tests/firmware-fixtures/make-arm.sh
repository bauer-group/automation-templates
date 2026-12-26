#!/usr/bin/env bash
#
# Makes the fixtures in arm/ again: two small Arm programs and the reports of the
# tools that the firmware templates run on them. Needed only when a fixture has to
# change; the tests read the committed files.
#
# Usage, on Ubuntu 24.04 with gcc-arm-none-eabi, cmake, ccache, cppcheck and gcovr:
#   bash tools/tests/firmware-fixtures/make-arm.sh OUT_DIR

set -euo pipefail

OUT="$(mkdir -p "$1" && cd "$1" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cd "$WORK"

cat > memory.ld <<'LD'
MEMORY
{
  FLASH (rx) : ORIGIN = 0x08000000, LENGTH = 64K
  RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 8K
  CCMRAM (rw) : ORIGIN = 0x10000000, LENGTH = 4K
  IDT_LIST (wx) : ORIGIN = 0xFFFFF7FF, LENGTH = 2K
}
ENTRY(main)
SECTIONS
{
  .text : { KEEP(*(.vectors)) *(.text*) *(.rodata*) } > FLASH
  .data : { *(.data*) } > RAM AT > FLASH
  .bss (NOLOAD) : { *(.bss*) *(COMMON) } > RAM
  /DISCARD/ : { *(.ARM.exidx*) *(.comment) }
}
LD
cat > main.c <<'C'
static unsigned table[8] = {1, 2, 3, 4, 5, 6, 7, 8};
static unsigned char buffer[256];
#ifdef USE_VERSION
const char start_message[] __attribute__((used, section(".vectors"))) = "demo " FIRMWARE_VERSION "\n";
#endif

unsigned sum(const unsigned *values, unsigned count)
{
    unsigned result = 0;
    for (unsigned i = 0; i < count; i++) {
        result += values[i];
    }
    return result;
}

int main(void)
{
    for (;;) {
        buffer[table[0] & 255U]++;
        table[1] = sum(table, 8);
    }
}
C

# The second program defines the version, but does not use it: it is in the debug
# data that -g3 writes, not in the flash image.
for NAME in version-used version-unused; do
  USE=(); [ "$NAME" = version-unused ] || USE=(-DUSE_VERSION)
  arm-none-eabi-gcc -mcpu=cortex-m4 -mthumb -Os -g3 -ffile-prefix-map="$WORK=." -DFIRMWARE_VERSION='"1.4.0"' "${USE[@]}" \
    -nostdlib -T memory.ld -Wl,-n -Wl,-Map="$OUT/$NAME.map" main.c -o "$OUT/$NAME.elf"
done
arm-none-eabi-nm -S --size-sort -t d "$OUT/version-used.elf" > "$OUT/symbols.txt"

# Host program with a passing, a failing and a disabled test, and an error for cppcheck
cat > CMakeLists.txt <<'CMAKE'
cmake_minimum_required(VERSION 3.28)
project(fixture C)
enable_testing()
add_compile_options(--coverage -O0)
add_link_options(--coverage)
add_executable(check check.c)
add_test(NAME adds COMMAND check 1)
add_test(NAME refuses COMMAND check 0)
add_test(NAME later COMMAND check 1)
set_tests_properties(later PROPERTIES DISABLED TRUE)
CMAKE
cat > check.c <<'C'
#include <stdio.h>
#include <string.h>

static int never(int index)
{
    int values[2] = {1, 2};
    return values[index];
}

int main(int argc, char **argv)
{
    if (argc > 1 && strcmp(argv[1], "1") == 0) {
        return 0;
    }
    printf("expected <1>, got %s\n", argc > 1 ? argv[1] : "nothing");
    return argc > 9 ? never(2) : 1;
}
C
export CCACHE_DIR="$WORK/ccache" CCACHE_COMPILERCHECK=content
for _ in 1 2; do   # the second build comes from the cache
  rm -rf build
  cmake -S . -B build -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_C_COMPILER_LAUNCHER=ccache > /dev/null
  cmake --build build > /dev/null
done
ccache --print-stats > "$OUT/ccache-stats.txt"
ctest --test-dir build -R 'adds|later' --output-junit "$OUT/ctest-passed.xml" > /dev/null
ctest --test-dir build --output-on-failure --output-junit "$OUT/ctest-failed.xml" > /dev/null && exit 1
gcovr -r . --object-directory build --cobertura "$OUT/cobertura.xml" > /dev/null
cppcheck --project=build/compile_commands.json --enable=warning,performance,portability --xml \
  --output-file="$OUT/cppcheck.xml" > /dev/null
# The tests put their own directory in place of this one.
sed -i "s|$WORK|/work|g" "$OUT"/*.xml "$OUT"/*.map
ls -l "$OUT"
