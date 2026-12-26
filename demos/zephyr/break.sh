#!/usr/bin/env bash
#
# Plants one error: the ring buffer accepts one byte too many. The demo workflow uses it as
# pre-build-command to show that a failing unit test makes the run red.
#
# Usage, in this directory: bash break.sh        Undo: git checkout lib/ringbuf.c

set -euo pipefail

sed -i 's/ring->count >= RINGBUF_SIZE/ring->count > RINGBUF_SIZE/' lib/ringbuf.c
grep -q 'ring->count > RINGBUF_SIZE' lib/ringbuf.c
