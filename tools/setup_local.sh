#!/usr/bin/env bash
# Install the optional CPU-only prop generator in a private user cache.
set -euo pipefail
export AI="${PARALLAX_AI_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/parallax/ai}"
[[ "$AI" == /* ]] || { echo 'PARALLAX_AI_CACHE must be an absolute path' >&2; exit 2; }
export HOME="$AI/home" TMPDIR="$AI/tmp" XDG_CACHE_HOME="$AI/cache" HF_HOME="$AI/hf"
export XDG_CONFIG_HOME="$AI/config" XDG_DATA_HOME="$AI/share" XDG_STATE_HOME="$AI/state"
export UV_CACHE_DIR="$AI/uv" UV_PYTHON_INSTALL_DIR="$AI/python" UV_PYTHON_BIN_DIR="$AI/bin"
export TORCH_HOME="$AI/torch" PIP_CACHE_DIR="$AI/pip" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export CUDA_VISIBLE_DEVICES="" HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
mkdir -p "$AI"/{home,tmp,cache,hf,config,share,state,uv,python,bin,model/dino,src}
cd "$AI"
fetch() {
    local path="$1" digest="$2" url="$3"
    if [[ -e "$path" ]]; then
        printf '%s  %s\n' "$digest" "$path" | sha256sum -c -
        return
    fi
    curl --proto '=https' --retry 2 --connect-timeout 15 --max-time 1800 -fsSL \
        --continue-at - "$url" --output "$path.part"
    printf '%s  %s\n' "$digest" "$path.part" | sha256sum -c -
    mv "$path.part" "$path"
}

model=https://huggingface.co/stabilityai/TripoSR/resolve/5b521936b01fbe1890f6f9baed0254ab6351c04a
dino=https://huggingface.co/facebook/dino-vitb16/resolve/f205d5d8e640a89a2b8ef0369670dfc37cc07fc2
fetch model/config.yaml 74ca708ce086bf68e97709ea6b3d91f14717921c04691e84043f0eb8fcc68e62 "$model/config.yaml"
fetch model/dino/config.json b87c0270b97db085fd82cf114a761fd0f62ae7914fbd407c752a2260646b689c "$dino/config.json"
echo 'Checking the 1.68 GB TripoSR checkpoint'
fetch model/model.ckpt 429e2c6b22a0923967459de24d67f05962b235f79cde6b032aa7ed2ffcd970ee "$model/model.ckpt"
test "$(stat -c %s model/model.ckpt)" = 1677246742
fetch src.tar.gz bcb414550dcfcb9f5ea6a7b9c12f2bbff889f5b4a564a493178393360d9034ec \
    https://codeload.github.com/VAST-AI-Research/TripoSR/tar.gz/107cefdc244c39106fa830359024f6a2f1c78871
tar -xzf src.tar.gz -C src --strip-components=1 --wildcards '*/tsr/*' '*/LICENSE'

uv --no-config python install 3.11
if [[ ! -x venv/bin/python ]]; then
    uv --no-config venv --managed-python --python 3.11 "$AI/venv"
fi
uv --no-config pip install --python "$AI/venv/bin/python" --index-url https://pypi.org/simple \
    --find-links https://download.pytorch.org/whl/cpu/torch/ 'torch==2.8.0+cpu' \
    numpy==1.26.4 omegaconf==2.3.0 transformers==4.46.3 Pillow==13.0.0 einops==0.8.1 \
    trimesh==4.8.3 imageio==2.37.0 scikit-image==0.25.2 xatlas==0.0.10 fast-simplification==0.1.12

# Keep upstream's network layers intact. Defer unused demo dependencies,
# point the ViT architecture at a local config and restrict checkpoint loading.
venv/bin/python - <<'PY'
from pathlib import Path

def patch(name, old, new):
    path = Path("src/tsr", name)
    text = path.read_text()
    if text.count(old) != 1:
        raise RuntimeError(f"Unexpected upstream source in {name}")
    path.write_text(text.replace(old, new))

patch("utils.py", "import rembg\n", "")
patch("utils.py", "        image = rembg.remove", "        import rembg\n        image = rembg.remove")
patch("models/isosurface.py", "from torchmcubes import marching_cubes\n", "")
patch("models/isosurface.py", "        self.mc_func:", "        from torchmcubes import marching_cubes\n        self.mc_func:")
patch("models/tokenizers/image.py", """hf_hub_download(
                    repo_id=self.cfg.pretrained_model_name_or_path,
                    filename="config.json",
                )""", """str(Path(__file__).resolve().parents[4] / "model/dino"), local_files_only=True""")
patch("models/tokenizers/image.py", "from huggingface_hub import hf_hub_download", "from pathlib import Path")
patch("system.py", 'torch.load(weight_path, map_location="cpu")',
      'torch.load(weight_path, map_location="cpu", weights_only=True, mmap=True)')
PY
echo "Ready. Local inference uses $AI/venv/bin/python"
