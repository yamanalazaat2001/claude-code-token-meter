#!/bin/sh
# macOS: double-click. Linux: sh start.command
cd "$(dirname "$0")" || exit 1
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then
  echo "Python 3.8 or newer was not found. Install it from https://www.python.org/downloads/ and try again."
  exit 1
fi
exec python3 token_meter.py
