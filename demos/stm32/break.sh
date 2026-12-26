#!/usr/bin/env bash
#
# Plants an error: ringbuf_push accepts one byte more than the buffer can hold.
# The demo workflow uses it to show that a failing host test stops the build.
# Undo it with: git checkout Lib/ringbuf.c

set -euo pipefail
cd "$(dirname "$0")"

sed -i 's/ring->count >= RINGBUF_SIZE/ring->count > RINGBUF_SIZE/' Lib/ringbuf.c
grep -q 'ring->count > RINGBUF_SIZE' Lib/ringbuf.c
echo "Lib/ringbuf.c is broken now"
