#!/usr/bin/env bash
# ==============================================================================
#  [07] Keybind Cheatsheet Popup & Quickshell Daemon
# ==============================================================================

set -Eeuo pipefail

install_compat_link() {
    local source="$1" destination="$2"
    if [[ -e "${destination}" || -L "${destination}" ]]; then
        if [[ "$(readlink -- "${destination}" 2>/dev/null || true)" != "${source}" ]]; then
            step_warn "Preserving existing helper: ${destination}"
        fi
        return 0
    fi
    # No force: a file created between the existence check and ln is preserved.
    sudo ln -s -- "${source}" "${destination}"
}

run_keybind_popup() {
    step_header 8 14 "Keybind Cheatsheet Popup Setup"

    local script_root
    script_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." 2>/dev/null && pwd -P)"

    # 1. Install Executables to /usr/local/bin
    step_info "Installing keybind management binaries to /usr/local/bin..."
    sudo install -m 755 "${script_root}/bin/nexora-keybinds-manager" "/usr/local/bin/nexora-keybinds-manager"
    sudo install -m 755 "${script_root}/bin/nexora-keybinds-start" "/usr/local/bin/nexora-keybinds-start"
    sudo install -m 755 "${script_root}/bin/nexora-keybinds-toggle" "/usr/local/bin/nexora-keybinds-toggle"
    sudo install -m 755 "${script_root}/bin/nexora-restore" "/usr/local/bin/nexora-restore"
    sudo install -m 755 "${script_root}/bin/nexora-default-browser" "/usr/local/bin/nexora-default-browser"

    # Also install to /usr/bin for universal access
    install_compat_link "/usr/local/bin/nexora-keybinds-start" "/usr/bin/nexora-keybinds-start"
    install_compat_link "/usr/local/bin/nexora-keybinds-toggle" "/usr/bin/nexora-keybinds-toggle"

    # 2. Shared Assets & Generator Location
    sudo mkdir -p "/usr/share/nexora/keybinds"
    install_compat_link "/usr/local/bin/nexora-keybinds-manager" "/usr/share/nexora/keybinds/gen-keybinds.py"

    # Keep previously shipped command names working for older Niri configs.
    for name in keybinds-manager keybinds-start keybinds-toggle restore default-browser; do
        install_compat_link "/usr/local/bin/nexora-${name}" "/usr/local/bin/eva-${name}"
    done
    install_compat_link "/usr/local/bin/nexora-keybinds-start" "/usr/bin/eva-keybinds-start"
    install_compat_link "/usr/local/bin/nexora-keybinds-toggle" "/usr/bin/eva-keybinds-toggle"

    # Ensure python3 has tomlkit/json requirements
    sudo pacman -S --needed --noconfirm python-json5 2>/dev/null || true

    # 4. Deploy Quickshell Keybinds QML Overlay
    step_info "Deploying Quickshell QML overlay to ~/.config/quickshell/keybinds/..."
    mkdir -p "${HOME}/.config/quickshell/keybinds"
    cp -r "${script_root}/configs/quickshell/keybinds"/* "${HOME}/.config/quickshell/keybinds/"
    if [[ -f "${HOME}/.config/quickshell/keybinds/theme_sync.py" ]]; then
        python3 "${HOME}/.config/quickshell/keybinds/theme_sync.py" >/dev/null 2>&1 || true
    fi

    # 5. Generate Initial keybinds.json
    step_info "Generating keybinds.json from active keybinds.kdl..."
    if "/usr/local/bin/nexora-keybinds-manager"; then
        step_success "Keybinds database generated successfully"
    else
        step_warn "Initial keybinds generation reported a warning, but setup will continue."
    fi

    # 6. Verify Niri Binding
    if grep -q "nexora-keybinds-toggle" "${HOME}/.config/niri/keybinds.kdl" || \
       grep -q "eva-keybinds-toggle" "${HOME}/.config/niri/keybinds.kdl"; then
        step_success "Niri overlay shortcut (Super + Shift + /) is configured"
    fi

    step_success "Keybind cheatsheet popup installed and verified"
}
