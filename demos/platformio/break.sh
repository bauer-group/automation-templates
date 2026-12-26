#!/usr/bin/env bash
#
# Plants an error in the ring buffer: it accepts one byte too many. The CI uses it to show that a failing test
# stops the build. Do not commit the result.

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

FILE=lib/ringbuf/ringbuf.c
sed -i 's/ring->count >= RINGBUF_SIZE/ring->count > RINGBUF_SIZE/' "$FILE"
grep -q 'ring->count > RINGBUF_SIZE' "$FILE" || { echo "$FILE has changed, adapt break.sh" >&2; exit 1; }
echo "$FILE now accepts one byte too many"
