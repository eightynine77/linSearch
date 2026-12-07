#!/bin/bash

# Navigate to the script's directory
cd "$(dirname "$(readlink -f "$0")")" || exit 1

# Create virtual environment if bin/ doesn't exist
if [ ! -d "./components/venv/bin" ]; then
    echo "Creating virtual environment..."
    echo ""
    python3 -m venv ./components/venv
fi

# Activate virtual environment
source "./components/venv/bin/activate"

# Install missing or outdated requirements
echo "Checking requirements..."
echo "================================"
echo ""
python -m pip install -r ./components/requirements.txt
echo ""

# Run the python app
python ./components/linSearch.py

deactivate

return 0 2>/dev/null || exit 0