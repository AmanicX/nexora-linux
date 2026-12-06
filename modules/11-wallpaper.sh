#!/usr/bin/env bash
# ==============================================================================
#  [11] Wallpaper Management & Noctalia Synchronization
# ==============================================================================

set -Eeuo pipefail

install_wallpapers() {
    local script_root="$1" wallpaper_dir="${HOME}/Pictures/Wallpapers"
    local default_name="wallpaperflare.com_wallpaper(22).jpg"
    local all_wallpapers=0
    mkdir -p -- "${wallpaper_dir}"

    if [[ "${OPT_ALL_WALLPAPERS:-0}" == "1" ]] ||
       ask_confirm "Download and install all wallpapers (about 827 MB)?" "n"; then
        all_wallpapers=1
    fi

    if (( all_wallpapers )); then
        if [[ "$(git -C "${script_root}" config --bool core.sparseCheckout 2>/dev/null || true)" == "true" ]]; then
            step_info "Fetching full wallpaper collection..."
            if ! git -C "${script_root}" sparse-checkout set --no-cone '/*'; then
                step_error "Could not fetch full wallpaper collection."
                return 1
            fi
        fi
        cp -n -- "${script_root}/assets/wallpapers"/* "${wallpaper_dir}/" || return 1
    else
        cp -n -- "${script_root}/assets/wallpapers/${default_name}" "${wallpaper_dir}/" || return 1
    fi
}

run_wallpaper() {
    step_header 12 14 "Wallpaper Management & Synchronization"

    local script_root
    script_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." 2>/dev/null && pwd -P)"

    # 1. Deploy the default wallpaper, or the full collection if requested.
    step_info "Deploying selected wallpapers to ~/Pictures/Wallpapers/..."
    if ! install_wallpapers "${script_root}"; then
        step_error "Could not install the bundled wallpapers."
        return 1
    fi

    local default_wp="${HOME}/Pictures/Wallpapers/wallpaperflare.com_wallpaper(22).jpg"

    # 2. Install Synchronization Binary
    step_info "Installing nexora-wallpaper-sync to /usr/local/bin..."
    sudo install -m 755 "${script_root}/bin/nexora-wallpaper-sync" "/usr/local/bin/nexora-wallpaper-sync"
    sudo install -d -m 755 /usr/local/libexec
    sudo install -o root -g root -m 755 "${script_root}/bin/nexora-wallpaper-install" /usr/local/libexec/nexora-wallpaper-install
    sudo install -o root -g root -m 755 "${script_root}/bin/nexora-greeter-select" /usr/local/libexec/nexora-greeter-select
    sudo install -d -o root -g root -m 755 /usr/share/sddm/faces

    # Replace the legacy broad cp grant, including on upgrades.
    # Legacy broad rule must only be removed when it is the exact Eva rule.
    if sudo test -f /etc/sudoers.d/eva-wallpaper-sync; then
        if sudo grep -Fqx 'ALL ALL=(root) NOPASSWD: /usr/bin/cp *' /etc/sudoers.d/eva-wallpaper-sync; then
            sudo rm -- /etc/sudoers.d/eva-wallpaper-sync
        else
            step_error "Review and remove /etc/sudoers.d/eva-wallpaper-sync manually before continuing."
            return 1
        fi
    fi
    local sync_user rule_file
    sync_user="$(id -un)"
    if [[ ! "${sync_user}" =~ ^[a-zA-Z_][a-zA-Z0-9_-]*\$?$ ]]; then
        step_error "Cannot safely create a sudoers rule for this username."
        return 1
    fi
    rule_file="$(mktemp)"
    printf '%s ALL=(root) NOPASSWD: /usr/local/libexec/nexora-wallpaper-install sddm, /usr/local/libexec/nexora-wallpaper-install grub, /usr/local/libexec/nexora-wallpaper-install avatar, /usr/local/libexec/nexora-wallpaper-install greeter-theme\n' \
        "${sync_user}" > "${rule_file}"
    if ! sudo visudo -cf "${rule_file}"; then
        rm -f -- "${rule_file}"
        step_error "Wallpaper permission rule failed validation."
        return 1
    fi
    sudo install -o root -g root -m 440 "${rule_file}" "/etc/sudoers.d/nexora-wallpaper-${sync_user}"
    rm -f -- "${rule_file}"

    # Remove only the exact per-user rule installed by the old Eva release.
    local legacy_rule="/etc/sudoers.d/eva-wallpaper-${sync_user}" old_command
    old_command="/usr/local/libexec/eva-wallpaper-install"
    if sudo test -f "${legacy_rule}" &&
       { sudo grep -Fqx "${sync_user} ALL=(root) NOPASSWD: ${old_command} sddm, ${old_command} grub" "${legacy_rule}" ||
         sudo grep -Fqx "${sync_user} ALL=(root) NOPASSWD: ${old_command} sddm, ${old_command} grub, ${old_command} avatar" "${legacy_rule}"; }; then
        sudo rm -- "${legacy_rule}"
    fi

    # 4. Deploy Systemd User Service for Background Watcher
    step_info "Setting up nexora-wallpaper-sync background user service..."
    mkdir -p "${HOME}/.config/systemd/user"
    cat << 'UNIT' > "${HOME}/.config/systemd/user/nexora-wallpaper-sync.service"
[Unit]
Description=Nexora Noctalia Wallpaper and Greeter Avatar Synchronizer
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart=/usr/local/bin/nexora-wallpaper-sync --watch
Restart=on-failure
RestartSec=5

[Install]
WantedBy=graphical-session.target
UNIT

    local legacy_service="${HOME}/.config/systemd/user/eva-wallpaper-sync.service"
    if [[ -e "${legacy_service}" || -L "${legacy_service}" ]]; then
        if [[ -f "${legacy_service}" && ! -L "${legacy_service}" ]] &&
           grep -Fxq 'ExecStart=/usr/local/bin/eva-wallpaper-sync --watch' "${legacy_service}"; then
            systemctl --user disable --now eva-wallpaper-sync.service || true
        else
            step_warn "Review the existing Eva wallpaper service manually; it was not changed."
        fi
    fi
    if systemctl --user daemon-reload && systemctl --user enable nexora-wallpaper-sync.service; then
        if systemctl --user is-active --quiet graphical-session.target; then
            systemctl --user restart nexora-wallpaper-sync.service
        fi
    else
        step_warn "Wallpaper watcher could not be enabled; retry in your graphical session."
    fi

    # 5. Run Initial Synchronization
    step_info "Running initial wallpaper synchronization..."
    if ! /usr/local/bin/nexora-wallpaper-sync "${default_wp}"; then
        step_warn "Initial wallpaper sync failed; check the permission rule and installed themes."
        return 1
    fi

    step_success "Wallpaper management & synchronization active"
}
