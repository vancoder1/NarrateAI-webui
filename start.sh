#!/usr/bin/env bash

# Go to the folder of this script
cd "$(dirname "$0")" || exit 1

# Find uv, it can be on PATH or in ~/.local/bin
export PATH="$PATH:$HOME/.local/bin"
if ! command -v uv >/dev/null 2>&1; then
    echo "uv is not installed, installing it for your user"
    export UV_NO_MODIFY_PATH=1
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf https://astral.sh/uv/install.sh | sh
    elif command -v wget >/dev/null 2>&1; then
        wget -qO- https://astral.sh/uv/install.sh | sh
    else
        echo "Neither curl nor wget is installed. Please install one of them and run this script again."
        exit 1
    fi
    if ! command -v uv >/dev/null 2>&1; then
        echo "Failed to install uv. See https://docs.astral.sh/uv/getting-started/installation/ to install it yourself."
        exit 1
    fi
fi

# Pick the PyTorch build for the graphics card, set NARRATE_TORCH to cpu, cu126 or cu132 to pick it yourself
TORCH="$NARRATE_TORCH"
if [ -z "$TORCH" ]; then
    TORCH=cpu
    if command -v nvidia-smi >/dev/null 2>&1; then
        IFS='., ' read -r major minor driver _ <<< "$(nvidia-smi --query-gpu=compute_cap,driver_version --format=csv,noheader 2>/dev/null | tail -1)"
        card=$(( ${major:-0} * 10 + ${minor:-0} ))
        [ "$card" -ge 50 ] && [ "${driver:-0}" -ge 525 ] && TORCH=cu126
        [ "$card" -ge 75 ] && [ "${driver:-0}" -ge 580 ] && TORCH=cu132
    fi
    [ "$TORCH" = cpu ] && echo "No NVIDIA card with a new enough driver found, using the processor"
fi

# Install Python and everything else, this is quick when nothing changed
echo "Installing what's missing, the first time takes a few minutes"
uv sync --locked --extra "$TORCH" || { echo "Failed to install. Check your internet connection and run this again."; exit 1; }

# Run NarrateAI
echo "Starting NarrateAI"
exec .venv/bin/python -m narrateai
