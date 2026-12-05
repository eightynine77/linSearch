#!/bin/bash

# Navigate to the script's directory
cd "$(dirname "$(readlink -f "$0")")" || exit 1

# Create virtual environment if bin/ doesn't exist
if [ ! -d "./components/venv/bin" ]; then
    echo "Creating virtual environment..."
    echo ""
    python3 -m venv ./components/venv
    echo "Installing requirements..."
    echo "================================"
    echo ""
    source "./components/venv/bin/activate"
    python -m pip install -r ./components/requirements.txt
else
    echo "Virtual environment already exists. Skipping installation."
    echo "================================"
    echo ""
    source "./components/venv/bin/activate"
fi

# Run the python app
python ./components/linSearch.py

deactivate

return 0 2>/dev/null || exit 0