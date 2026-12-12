#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
name=M1-KR15-CJ
rm -rf dist && mkdir -p "dist/$name"
cp README.md PRESENTATION.md start.bat "dist/$name/"
cp docs/documentation.docx "dist/$name/"
cp -r cpp java config data tools scripts results docs "dist/$name/"
rm -rf "dist/$name/cpp/build" "dist/$name/java/target" "dist/$name/data/traffic" "dist/$name/results/tmp" "dist/$name/results/gui" "dist/$name/scripts/__pycache__"
mkdir -p "dist/$name/data/traffic"
(cd dist && python -c "import shutil, sys; shutil.make_archive(sys.argv[1], \"zip\", \".\", sys.argv[1])" "$name")  # python: zip is missing on Windows Git Bash
echo "dist/$name.zip"
