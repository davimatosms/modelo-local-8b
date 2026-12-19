#!/usr/bin/env bash
# Desfaz o início automático do Rio.
set -euo pipefail
LABEL="com.rio.assistant"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$PLIST"
echo "O Rio não vai mais abrir sozinho. (O Ollama continua como estava.)"
