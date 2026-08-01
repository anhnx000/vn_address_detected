#!/usr/bin/env bash
# Tải sẵn toàn bộ wheel vào wheels/ để build image KHÔNG cần mạng.
# Chạy trên máy có mạng, rồi bàn giao cả thư mục deploy/ cho bên deploy.
#
#   bash scripts/vendor_wheels.sh          # bản gọn (mặc định)
#   bash scripts/vendor_wheels.sh ner      # bản kèm GLiNER (~3GB)
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"          # phụ thuộc khai báo ở pyproject.toml
VARIANT="${1:-slim}"
TARGET="$ROOT"
[ "$VARIANT" = "ner" ] && TARGET="$ROOT[ner]"

# Wheel phải khớp nền tảng của image (python:3.11-slim = linux x86_64, cp311)
python -m pip download "$TARGET" -d "$HERE/wheels" \
    --platform manylinux2014_x86_64 --python-version 3.11 \
    --implementation cp --only-binary=:all: "${@:2}"

echo
echo "-> $(ls "$HERE/wheels" | wc -l) wheel, $(du -sh "$HERE/wheels" | cut -f1)"
echo "   Giờ 'docker build' sẽ tự cài offline từ thư mục này."
