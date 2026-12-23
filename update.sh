#!/usr/bin/env bash

# Go to the folder of this script
cd "$(dirname "$0")" || exit 1

# The update runs with the environment start.sh makes
if [ ! -x .venv/bin/python ]; then
    echo "NarrateAI is not installed yet. Run start.sh first."
    exit 1
fi

# Update with git or from GitHub
# exec, so bash reads nothing from this file after the update replaces it
exec .venv/bin/python -m narrateai.update
