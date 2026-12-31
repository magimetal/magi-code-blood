#!/bin/sh
set -eu
exec python3 -B "$(dirname "$0")/check-package-distribution.py" "$@"
