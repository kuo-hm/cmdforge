#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLI_PATH="${PROJECT_DIR}/cmdforge_cli.py"
ICON_SRC="${PROJECT_DIR}/assets/dev.cmdforge.App.svg"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"

mkdir -p "${BIN_DIR}" "${APP_DIR}" "${ICON_DIR}"

chmod +x "${CLI_PATH}"

cat > "${BIN_DIR}/cmdforge" <<EOF
#!/bin/sh
exec python3 "${CLI_PATH}" "\$@"
EOF
chmod +x "${BIN_DIR}/cmdforge"

cp "${ICON_SRC}" "${ICON_DIR}/dev.cmdforge.App.svg"

cat > "${APP_DIR}/cmdforge.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=CmdForge
Comment=Create global terminal commands and multi-terminal workflows
Exec=${BIN_DIR}/cmdforge
Icon=dev.cmdforge.App
Terminal=false
Categories=Utility;Development;
StartupWMClass=dev.cmdforge.App
EOF

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "${HOME}/.local/share/icons/hicolor" 2>/dev/null || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APP_DIR}" 2>/dev/null || true
fi

echo "Installed ${BIN_DIR}/cmdforge"
echo "Installed ${ICON_DIR}/dev.cmdforge.App.svg"
echo "Installed ${APP_DIR}/cmdforge.desktop"
