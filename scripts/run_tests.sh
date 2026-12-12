#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 tools/gen_graphs.py > /dev/null
cmake -S cpp -B cpp/build -DCMAKE_BUILD_TYPE=Release > /dev/null
cmake --build cpp/build -j > /dev/null
./cpp/build/graph_tests
(cd java && mvn -q -B test)
for g in data/graphs/test/invalid_*.csv; do
  if ./cpp/build/graph_exec --graph "$g" --repeats 1 --warmup 0 > /dev/null 2>&1; then
    echo "invalid graph accepted: $g"
    exit 1
  fi
done
echo "all tests passed"
