#!/bin/bash
# Quick setup for Anki helper alias

SHELL_CONFIG=""

# Detect shell
if [ -n "$ZSH_VERSION" ]; then
    SHELL_CONFIG="$HOME/.zshrc"
elif [ -n "$BASH_VERSION" ]; then
    SHELL_CONFIG="$HOME/.bashrc"
fi

if [ -z "$SHELL_CONFIG" ]; then
    echo "Could not detect shell. Please add this manually to your shell config:"
    echo ""
    echo "alias anki-helper='~/Documents/anki\ scripts/anki.sh'"
    exit 1
fi

# Check if alias already exists
if grep -q "alias anki-helper=" "$SHELL_CONFIG" 2>/dev/null; then
    echo "✓ Alias already exists in $SHELL_CONFIG"
else
    echo "Adding alias to $SHELL_CONFIG..."
    echo "" >> "$SHELL_CONFIG"
    echo "# Anki helper menu" >> "$SHELL_CONFIG"
    echo "alias anki-helper='~/Documents/anki\ scripts/anki.sh'" >> "$SHELL_CONFIG"
    echo "✓ Alias added!"
fi

echo ""
echo "To use it now, run:"
echo "  source $SHELL_CONFIG"
echo ""
echo "Then you can simply type:"
echo "  anki-helper"
echo ""
