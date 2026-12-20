#!/usr/bin/env bash
set -euo pipefail
# Commands operate only on the mounted runtime; no migration or reset on startup.
if [ "$#" -eq 0 ]; then set -- serve; fi
exec python -m packages.container_runtime "$@"
