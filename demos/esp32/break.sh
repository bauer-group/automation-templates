#!/usr/bin/env bash
#
# Plants a fault: a full buffer accepts one more byte and loses the oldest one. The host tests
# have to find it. The workflow demo-esp32.yml uses this script to show that a failing test
# really stops the build.

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
sed -i 's/ring->count >= RINGBUF_SIZE/ring->count > RINGBUF_SIZE/' components/ringbuf/ringbuf.c
grep -q 'ring->count > RINGBUF_SIZE' components/ringbuf/ringbuf.c
