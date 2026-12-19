#!/usr/bin/env bash
# Instala o Caramel-2 (voz do Rio) dentro do projeto, em vendor/caramel-2.
# Rode com o .venv do Rio ativado:  bash scripts/setup_caramel.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f vendor/caramel-2/caramel.py ]; then
  mkdir -p vendor
  git clone --depth 1 https://github.com/naklecha/caramel-2.git vendor/caramel-2
fi

# O requirements.txt do Caramel trava versões antigas (mlx, numpy, huggingface-hub)
# que quebrariam o Whisper. O código só precisa destas duas além do que o Rio já tem:
# tokenizers 1.0 removeu Tokenizer.encode(), que o Caramel usa: trava a 0.22.2.
pip install pyloudnorm "tokenizers==0.22.2"

# Pesos do modelo (~2.4 GB)
hf download naklecha/caramel-2 \
  config.json tokenizer.json model.safetensors vocoder.safetensors voices.safetensors \
  --local-dir vendor/caramel-2/weights

echo "Caramel-2 pronto em vendor/caramel-2"
