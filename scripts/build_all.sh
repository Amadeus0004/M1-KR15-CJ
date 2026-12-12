#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cmake -S cpp -B cpp/build -DCMAKE_BUILD_TYPE=Release
cmake --build cpp/build -j
(cd java && mvn -q -B -DskipTests package)
