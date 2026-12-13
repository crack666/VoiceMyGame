#!/usr/bin/env bash
# Baut die venv fuer stimmen_vergleich.py in WSL (ext4, nicht /mnt/d). Stand 13.12.2026.
#   bash experimente/stimmen_umgebung.sh
# Pocket-TTS laedt aus dem gesperrten HF-Repo kyutai/pocket-tts: braucht den HF-Token in
# ~/.cache/huggingface/token (in WSL vorhanden, Bedingungen schon akzeptiert, Jarvis #54).
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"   # uv; ohne Login-Shell fehlt der Pfad
V="$HOME/.venvs/spiel-vorleser-tts"
[ -d "$V" ] || uv venv --python 3.12 "$V"
. "$V/bin/activate"
uv pip install --index-strategy unsafe-best-match \
  --extra-index-url https://download.pytorch.org/whl/cpu \
  torch pocket-tts soundfile numpy scipy huggingface_hub piper-tts \
  espeakng-loader phonemizer-fork
# Kokoro-Deutsch: Forks laut Thorsten-Voice/Kokoro-README. kokoro zieht misaki[en] und
# damit spacy<4; uv waehlt dann spacy 2.0.17, das nicht baut. Darum --no-deps und spacy 3 selbst.
uv pip install "git+https://github.com/semidark/misaki.git@6d252a2e02f3b030f22f56686f1a73786c16ffc8"
uv pip install --no-deps "git+https://github.com/semidark/kokoro.git"
uv pip install loguru transformers num2words "spacy>=3.8,<4"
mkdir -p "$HOME/.cache/piper-voices"
python -m piper.download_voices --download-dir "$HOME/.cache/piper-voices" de_DE-thorsten-high
python - <<'EOF'
from huggingface_hub import hf_hub_download
for f in ["config.json", "model.pth", "voices/thorsten.pt"]:
    hf_hub_download("Thorsten-Voice/Kokoro", f)
hf_hub_download("hexgrad/Kokoro-82M", "config.json")
EOF
python -c "import kokoro, misaki.de, piper, pocket_tts; print('stimmen-umgebung ok')"
