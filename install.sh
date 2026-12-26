#!/usr/bin/env bash
set -e

APP_DIR="/opt/shonga-health"
BIN_LINK="/usr/local/bin/shonga-health"

echo "==> Installing system dependencies on Fedora..."
if command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y python3 python3-pip python3-pyside6 python3-matplotlib python3-pillow python3-docx || true
fi

echo "==> Copying Shonga Health Suite to $APP_DIR..."
sudo mkdir -p "$APP_DIR"
sudo cp -r shonga_health "$APP_DIR/"
sudo cp requirements.txt "$APP_DIR/"

if ! python3 -c "import docx" >/dev/null 2>&1; then
    sudo pip3 install --target="$APP_DIR/vendor" python-docx
fi

echo "==> Creating launcher at $BIN_LINK..."
sudo tee "$BIN_LINK" >/dev/null << 'LAUNCHER'
#!/usr/bin/env bash
export PYTHONPATH="/opt/shonga-health:/opt/shonga-health/vendor:$PYTHONPATH"
exec python3 -m shonga_health.app "$@"
LAUNCHER
sudo chmod +x "$BIN_LINK"

echo "==> Done! Launch anytime by running: shonga-health"
