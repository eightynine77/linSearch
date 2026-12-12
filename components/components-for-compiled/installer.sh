#!/bin/bash

# Resolve the absolute path of the directory containing this script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" &> /dev/null && pwd)"
EXEC_PATH="$SCRIPT_DIR/components/linSearch"
SYMLINK_PATH="/usr/local/bin/linSearch"
DIALOG_EXEC="$SCRIPT_DIR/components/dialog"

install_app() {
    if [ ! -f "$EXEC_PATH" ]; then
        "$DIALOG_EXEC" --msgbox "Error: Executable not found at $EXEC_PATH" 0 0
        exit 1
    fi
    
    # 1. Prompt for .desktop file installation scope using dialog menu
    # 3>&1 1>&2 2>&3 swaps stdout/stderr so we can capture the menu choice into a variable
    SCOPE=$("$DIALOG_EXEC" --clear --title "linSearch Setup" \
        --menu "Choose where to install the .desktop file:" 0 0 2 \
        "System" "All users (requires sudo password)" \
        "User" "Current user only" \
        3>&1 1>&2 2>&3)
        
    # Exit if user hits Cancel or ESC
    if [ -z "$SCOPE" ]; then
        clear
        exit 0
    fi

    # Clear the dialog UI so sudo can prompt for a password cleanly if needed
    clear 
    
    echo "Creating symlink in $SYMLINK_PATH..."
    sudo ln -sf "$EXEC_PATH" "$SYMLINK_PATH"
    
    DESKTOP_CONTENT="[Desktop Entry]
Name=linSearch
Exec=$SYMLINK_PATH
Icon=utilities-terminal
Type=Application
Categories=Utility;
Terminal=false"

    # 2. Always create and make executable the local .desktop file in the program's root folder
    echo "$DESKTOP_CONTENT" > "$SCRIPT_DIR/linSearch.desktop"
    chmod +x "$SCRIPT_DIR/linSearch.desktop"

    # 3. Handle System vs User installation
    if [ "$SCOPE" = "System" ]; then
        echo "Installing system-wide .desktop file..."
        echo "$DESKTOP_CONTENT" | sudo tee /usr/share/applications/linSearch.desktop > /dev/null
        sudo chmod +x /usr/share/applications/linSearch.desktop
        sudo update-desktop-database /usr/share/applications/ 2>/dev/null || true
    elif [ "$SCOPE" = "User" ]; then
        echo "Installing user .desktop file..."
        mkdir -p "$HOME/.local/share/applications"
        echo "$DESKTOP_CONTENT" > "$HOME/.local/share/applications/linSearch.desktop"
        chmod +x "$HOME/.local/share/applications/linSearch.desktop"
        update-desktop-database "$HOME/.local/share/applications/" 2>/dev/null || true
    fi
    
    "$DIALOG_EXEC" --clear --msgbox "Installation complete!\n\nYou can now find and launch linSearch from your Applications Menu.\n\nYou can also add linSearch to your desktop or panel for quicker access or simply launch the app by double-clicking the application launcher in the same folder this installer is located." 0 0
    clear
}

uninstall_app() {
    clear # Clear TUI for sudo prompt
    echo "Uninstalling linSearch..."
    
    sudo rm -f "$SYMLINK_PATH"
    sudo rm -f /usr/share/applications/linSearch.desktop
    rm -f "$HOME/.local/share/applications/linSearch.desktop"
    
    # Also remove the one created in the program's root folder
    rm -f "$SCRIPT_DIR/linSearch.desktop"
    
    sudo update-desktop-database /usr/share/applications/ 2>/dev/null || true
    update-desktop-database "$HOME/.local/share/applications/" 2>/dev/null || true
    
    "$DIALOG_EXEC" --clear --title "linSearch Setup" --msgbox "Uninstallation complete." 0 0
    clear
}

# Main Entry Point
ACTION=$("$DIALOG_EXEC" --clear --title "linSearch Installer" \
    --menu "choose an action:" 0 0 3 \
    "Install" "install linSearch" \
    "Uninstall" "uninstall linSearch" \
    "Launch" "run linSearch" \
    3>&1 1>&2 2>&3)
    
case "$ACTION" in
    Install) install_app ;;
    Uninstall) uninstall_app ;;
    Launch) 
        clear
        "$EXEC_PATH"
        ;;
    *) 
        clear
        exit 0 
        ;;
esac