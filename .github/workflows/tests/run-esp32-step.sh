#!/usr/bin/env bash
#
# Runs one step of esp32-build.yml outside of the workflow, for demo-esp32.yml.
#
# The steps read the variables that their job sets. This script fills them with the values of
# one build of the demo (ESP32-C3, configuration "signed"), so that a test names only what it
# changes. A variable that a step does not know is an error, see tools/run_workflow_step.py.
#
# Usage: run-esp32-step.sh JOB STEP [NAME=VALUE]... [--expect-failure REGEX]
#        run-esp32-step.sh build size-budget INPUT_SIZE_BUDGET=APP=1% --expect-failure 'APP .* over budget'

set -euo pipefail

JOB="$1"
STEP="$2"
shift 2

declare -A VALUES=()
case "$JOB" in
  prepare)
    VALUES=([INPUT_IDF_VERSION]=v6.1.1 [INPUT_TARGETS]='["esp32c3"]' [INPUT_CONFIGS]='["signed"]'
      [INPUT_EMULATOR]=auto [INPUT_PROJECT_PATH]=demos/esp32 [INPUT_PROJECT_NAME]=demo-esp32 [INPUT_VERSION]=""
      [INPUT_HOST_TESTS]="" [INPUT_SIMULATION_TESTS]="" [INPUT_SIMULATION_BUILDS]="" [INPUT_SIZE_BUDGET]=""
      [INPUT_SIGNING_PUBLIC_KEY]="")
    ;;
  build)
    VALUES=([FIRMWARE_VERSION]=0.0.0-demo.1 [FIRMWARE_PROJECT]=demo-esp32 [FIRMWARE_COMMIT]="$GITHUB_SHA"
      [FIRMWARE_RELEASE]=true [FIRMWARE_BUILD]=esp32c3-signed [FIRMWARE_TARGET]=esp32c3
      [FIRMWARE_CONFIG]=signed [FIRMWARE_KEY_TYPE]=rsa-3072)
    ;;
  host-tests) VALUES=([FIRMWARE_VERSION]=0.0.0-demo.1) ;;
  simulation)
    VALUES=([FIRMWARE_VERSION]=0.0.0-demo.1 [FIRMWARE_TARGET]=esp32c3 [FIRMWARE_CONFIG]=default
      [FIRMWARE_EMULATOR]=qemu)
    ;;
  sign) VALUES=([FIRMWARE_PUBLIC_KEY]="" [FIRMWARE_BUILD]=esp32c3-signed [FIRMWARE_TARGET]=esp32c3) ;;
esac

OPTIONS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --expect-failure)
      OPTIONS+=("$1" "$2")
      shift 2
      ;;
    *=*)
      VALUES["${1%%=*}"]="${1#*=}"
      shift
      ;;
    *)
      echo "Expected NAME=VALUE or --expect-failure REGEX, got: $1" >&2
      exit 2
      ;;
  esac
done
for NAME in "${!VALUES[@]}"; do OPTIONS+=(--env "$NAME=${VALUES[$NAME]}"); done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
exec python3 -I "$ROOT/tools/run_workflow_step.py" "$ROOT/.github/workflows/esp32-build.yml" "$JOB" "$STEP" \
  "${OPTIONS[@]}"
