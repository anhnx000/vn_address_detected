#!/usr/bin/env bash
# Copy weight NER + tokenizer từ cache HuggingFace LOCAL vào deploy/weight/.
# KHÔNG tải lại mạng — chỉ rsync/cp từ ~/.cache/huggingface (hoặc HF_CACHE).
#
#   bash scripts/fetch_weights.sh
#   bash scripts/fetch_weights.sh /đường/dẫn/weight
#   HF_CACHE=/path/to/.cache/huggingface bash scripts/fetch_weights.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$HERE/weight}"
MODEL_DIR_NAME="${NER_MODEL:-gliner_multi-v2.1}"
HF_CACHE="${HF_CACHE:-${HOME}/.cache/huggingface}"

GLINER_HUB="$HF_CACHE/hub/models--urchade--gliner_multi-v2.1"
MDEBERTA_HUB="$HF_CACHE/hub/models--microsoft--mdeberta-v3-base"

die() { echo "ERROR: $*" >&2; exit 1; }

[ -d "$GLINER_HUB/snapshots" ] || die "không thấy cache GLiNER tại $GLINER_HUB
  Tải một lần bằng: huggingface-cli download urchade/gliner_multi-v2.1
  rồi chạy lại script này để COPY vào weight/."
[ -d "$MDEBERTA_HUB" ] || die "không thấy cache tokenizer tại $MDEBERTA_HUB
  Tải một lần bằng: huggingface-cli download microsoft/mdeberta-v3-base"

SNAP="$(ls -d "$GLINER_HUB/snapshots"/*/ 2>/dev/null | head -1)"
[ -n "$SNAP" ] || die "cache GLiNER không có snapshot nào trong $GLINER_HUB/snapshots"

MODEL_DEST="$DEST/$MODEL_DIR_NAME"
HF_DEST="$DEST/hf"

echo ">> copy LOCAL (không mạng)"
echo "   GLiNER snapshot : $SNAP"
echo "                -> : $MODEL_DEST"
echo "   tokenizer hub   : $MDEBERTA_HUB"
echo "                -> : $HF_DEST/hub/models--microsoft--mdeberta-v3-base"
echo "   HF_HOME         : $HF_DEST"

rm -rf "$MODEL_DEST"
mkdir -p "$MODEL_DEST" "$HF_DEST/hub"

# -L: follow symlink blobs của HF hub → file thật trong weight/
rsync -aL --info=progress2 "$SNAP" "$MODEL_DEST/"

# Copy cả cây hub tokenizer (blobs + snapshots + refs) để HF offline resolve được
rm -rf "$HF_DEST/hub/models--microsoft--mdeberta-v3-base"
rsync -a --info=progress2 "$MDEBERTA_HUB/" \
  "$HF_DEST/hub/models--microsoft--mdeberta-v3-base/"

echo
echo "Kiểm tra:"
du -sh "$MODEL_DEST" "$HF_DEST"
ls "$MODEL_DEST" | head
echo "OK — weight sẵn sàng tại $DEST"
