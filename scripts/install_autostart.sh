#!/usr/bin/env bash
# Faz o Rio abrir sozinho quando você entra no Mac (LaunchAgent do macOS).
# Uso:  bash scripts/install_autostart.sh
# Desfazer:  bash scripts/uninstall_autostart.sh
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
PY="$ROOT/.venv/bin/python"
LABEL="com.rio.assistant"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

if [ ! -x "$PY" ]; then
  echo "Não achei $PY. Crie o ambiente virtual primeiro (veja o README)."; exit 1
fi
mkdir -p "$ROOT/logs" "$HOME/Library/LaunchAgents"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$ROOT/rio_app.py</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <!-- Reinicia só se travar; "Quit Rio" no menu encerra de verdade. -->
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>LimitLoadToSessionType</key><string>Aqua</string>
  <key>ProcessType</key><string>Interactive</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>StandardOutPath</key><string>$ROOT/logs/launchd.log</string>
  <key>StandardErrorPath</key><string>$ROOT/logs/launchd.log</string>
</dict>
</plist>
EOF

# Ollama também precisa subir no login.
if ! curl -s --max-time 2 http://127.0.0.1:11434/api/version >/dev/null; then
  if command -v brew >/dev/null && brew list ollama >/dev/null 2>&1; then
    echo "Configurando o Ollama para iniciar com o Mac (brew services)..."
    brew services start ollama
  else
    echo "Aviso: o Ollama não está rodando. Abra o app Ollama e deixe-o abrir no login."
  fi
fi

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Pronto: o Rio vai abrir sozinho quando você entrar no Mac (e já está abrindo agora)."
echo "Logs em $ROOT/logs/"
