#!/usr/bin/env bash
#
# Installs Ubuntu packages for a job, as root in a container or with sudo on a runner.
# Packages that are there already cost nothing: the package lists are loaded only when
# something is missing.
#
# Usage: bash apt-install.sh PACKAGE...

set -euo pipefail

MISSING=()
for PACKAGE in "$@"; do
  if [[ ! "$PACKAGE" =~ ^[a-z0-9][a-z0-9.+-]+$ ]]; then
    echo "::error title=Packages::\"$PACKAGE\" is not the name of a package." >&2
    exit 2
  fi
  if [ "$(dpkg-query --show --showformat='${db:Status-Status}' "$PACKAGE" 2> /dev/null)" != installed ]; then
    MISSING+=("$PACKAGE")
  fi
done
if [ ${#MISSING[@]} -eq 0 ]; then
  echo "Installed already: $*"
  exit 0
fi

SUDO=()
[ "$(id -u)" -eq 0 ] || SUDO=(sudo)

# The lock: on a fresh machine the automatic updates of Ubuntu can still be running
for ATTEMPT in 1 2 3; do
  if "${SUDO[@]}" apt-get -o DPkg::Lock::Timeout=60 update -qq &&
    "${SUDO[@]}" env DEBIAN_FRONTEND=noninteractive \
      apt-get -o DPkg::Lock::Timeout=60 install -y -qq --no-install-recommends "${MISSING[@]}"; then
    exit 0
  fi
  echo "apt-get failed, attempt $ATTEMPT of 3" >&2
  [ "$ATTEMPT" -eq 3 ] || sleep $((ATTEMPT * 10))
done
echo "::error title=Packages::These packages could not be installed: ${MISSING[*]}." >&2
exit 1
