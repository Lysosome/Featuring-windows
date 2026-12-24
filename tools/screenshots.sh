#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p docs/images build
temp=$(mktemp -d "$PWD/build/snapshots.XXXXXX")
trap 'rm -rf "$temp"' EXIT
swiftc -swift-version 5 -target arm64-apple-macos14 -D UITEST src/main.swift tests/Console.swift -o "$temp/Preview"
{ cat src/studio.html src/console.js; printf '\n</script></body></html>\n'; } > "$temp/studio.html"
"$temp/Preview" "$PWD/docs/images"
