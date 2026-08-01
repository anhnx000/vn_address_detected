#!/usr/bin/env bash
# Chạy API + UI trên GPU bằng .venv-cuda, dạng systemd --user (sống bền,
# không bị kill khi đóng terminal / Cursor agent).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DEPLOY="$(cd "$HERE/.." && pwd)"
ROOT="$(cd "$DEPLOY/.." && pwd)"
VENV="${VENV:-$ROOT/.venv-cuda/bin/python}"
PORT="${PORT:-8000}"
UNIT="${UNIT:-vn-address-gpu}"

if [[ ! -x "$VENV" ]]; then
  echo "ERROR: không thấy $VENV" >&2
  exit 1
fi

# Dừng unit cũ / process chiếm cổng
systemctl --user stop "$UNIT" 2>/dev/null || true
fuser -k "${PORT}/tcp" 2>/dev/null || true
sleep 1

echo ">> start $UNIT (GPU via .venv-cuda)"
systemd-run --user --unit="$UNIT" \
  --working-directory="$DEPLOY" \
  --setenv=WEIGHT_DIR="${WEIGHT_DIR:-$DEPLOY/weight}" \
  --setenv=HF_HOME="${HF_HOME:-${WEIGHT_DIR:-$DEPLOY/weight}/hf}" \
  --setenv=HF_HUB_OFFLINE=1 \
  --setenv=NER_MODEL="${NER_MODEL:-gliner_multi-v2.1}" \
  --setenv=ENABLE_UI=1 \
  --setenv=PYTHONNOUSERSITE=1 \
  --property=Restart=on-failure \
  "$VENV" -m uvicorn vnaddress.web.main:app --host 0.0.0.0 --port "$PORT" --workers 1

for i in $(seq 1 40); do
  if curl -sf "http://127.0.0.1:${PORT}/health" >/dev/null; then
    echo ">> healthy"
    curl -sf -o /dev/null -w "   /health  %{http_code}\n" "http://127.0.0.1:${PORT}/health"
    curl -sf -o /dev/null -w "   /ui/     %{http_code}\n" "http://127.0.0.1:${PORT}/ui/"
    IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
    echo ">> UI:  http://127.0.0.1:${PORT}/ui/"
    [[ -n "$IP" ]] && echo ">>      http://${IP}:${PORT}/ui/"
    echo ">> log: journalctl --user -u $UNIT -f"
    echo ">> stop: systemctl --user stop $UNIT"
    exit 0
  fi
  sleep 0.5
done

echo "ERROR: không healthy — journalctl --user -u $UNIT -n 50 --no-pager" >&2
systemctl --user status "$UNIT" --no-pager || true
exit 1
