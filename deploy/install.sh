#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/www/wwwroot/nudity-scanner}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
SERVICE_USER="${SERVICE_USER:-www}"

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root (aaPanel terminal / sudo)."
  exit 1
fi

cd "$APP_DIR"

echo "== Python =="
"$PYTHON_BIN" --version
if ! "$PYTHON_BIN" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "ERROR: Python 3.11+ is required (3.12 recommended)."
  echo "Install Python 3.12 from aaPanel Python Manager, then run:"
  echo "  PYTHON_BIN=/www/server/python_manager/versions/3.12.x/bin/python3 bash deploy/install.sh"
  exit 1
fi

echo "== Memory / disk =="
mem_mb=$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo)
disk_mb=$(df -Pm "$APP_DIR" | awk 'NR==2{print $4}')
echo "RAM: ${mem_mb} MB | Free disk: ${disk_mb} MB"
if [ "$mem_mb" -lt 1800 ]; then
  echo "WARNING: less than 2 GB RAM. Add swap before production use."
fi
if [ "$disk_mb" -lt 3500 ]; then
  echo "WARNING: less than 3.5 GB free disk. TensorFlow + venv need about 2.2 GB."
fi

echo "== venv =="
if [ ! -d venv ]; then
  "$PYTHON_BIN" -m venv venv
fi
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt
./venv/bin/pip cache purge

echo "== Model weights =="
export OPENNSFW2_HOME="$APP_DIR"
export OPENNSFW2_KERAS="tf-keras"
mkdir -p "$APP_DIR/.opennsfw2/weights"
if [ ! -s "$APP_DIR/.opennsfw2/weights/open_nsfw_weights.h5" ]; then
  echo "Downloading OpenNSFW2 weights (~24 MB)..."
  ./venv/bin/python - <<'PY'
import os
os.environ.setdefault("OPENNSFW2_KERAS", "tf-keras")
import opennsfw2 as n2
n2.make_open_nsfw_model()
print("weights ready")
PY
else
  echo "Weights already present."
fi
chown -R "$SERVICE_USER:$SERVICE_USER" "$APP_DIR/.opennsfw2" || true

echo "== systemd =="
install -m 644 "$APP_DIR/deploy/nudity-scanner.service" /etc/systemd/system/nudity-scanner.service
systemctl daemon-reload
systemctl enable nudity-scanner
systemctl restart nudity-scanner

echo "== Health check (up to 120s for model load) =="
./venv/bin/python - <<'PY'
from PIL import Image
Image.new("RGB", (224, 224), (128, 128, 128)).save("/tmp/nudity_health.jpg", "JPEG")
PY
for i in $(seq 1 24); do
  if curl -fsS --max-time 5 -X POST http://127.0.0.1:8000/scan \
      -F "file=@/tmp/nudity_health.jpg" -o /tmp/nudity_health.json; then
    echo "OK: $(cat /tmp/nudity_health.json)"
    break
  fi
  echo "waiting for model load... ($i/24)"
  sleep 5
done

echo "== Status =="
systemctl status nudity-scanner --no-pager || true
echo "Logs: journalctl -u nudity-scanner -f"
