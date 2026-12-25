#!/usr/bin/env bash
# ==============================================================================
#  [09] HyperFluent GRUB Bootloader Theme Setup
# ==============================================================================

set -Eeuo pipefail

generate_and_publish_grub_config() {
    local destination="$1" defaults="$2" backup="$3" staged=""
    if staged="$(sudo mktemp "${destination}.nexora.XXXXXXXX")" &&
       sudo grub-mkconfig -o "${staged}" &&
       sudo test -s "${staged}" &&
       sudo grub-script-check "${staged}" &&
       sudo mv -fT -- "${staged}" "${destination}"; then
        return 0
    fi

    step_error "GRUB generation, validation or publication failed; restoring previous defaults."
    if ! sudo cp -- "${backup}" "${defaults}"; then
        step_error "GRUB defaults rollback failed. Restore ${backup} before retrying."
    fi
    if [[ -n "${staged}" ]]; then
        sudo rm -f -- "${staged}" "${staged}.new" ||
            step_error "Could not remove GRUB staging files: ${staged}"
    fi
    return 1
}

configure_grub_menu_defaults() {
    local conf="${1:-/etc/default/grub}"
    [[ -f "${conf}" ]] || return 0

    # 1. Enable os-prober so Windows and other Linux installations appear in GRUB.
    step_info "Ensuring os-prober is installed for multi-OS detection..."
    if ! command -v os-prober >/dev/null 2>&1; then
        sudo pacman -S --needed --noconfirm os-prober ||
            step_warn "os-prober install failed; continuing without multi-OS detection."
    fi

    # 2. Enable OS detection and flatten the menu cleanly (idempotent).
    step_info "Tuning GRUB menu defaults in ${conf}..."
    local entry key
    for entry in \
        'GRUB_DISABLE_OS_PROBER=false' \
        'GRUB_DISABLE_RECOVERY="true"' \
        'GRUB_DISABLE_SUBMENU=y' \
        'GRUB_TIMEOUT=5'
    do
        key="${entry%%=*}"
        if grep -qE "^[[:space:]]*#*[[:space:]]*${key}=" "${conf}"; then
            sudo sed -i -E "s|^[[:space:]]*#*[[:space:]]*${key}=.*|${entry}|" "${conf}"
        else
            printf '%s\n' "${entry}" | sudo tee -a "${conf}" >/dev/null
        fi
    done
}

run_grub() {
    step_header 10 14 "HyperFluent GRUB Theme Setup"
    export GRUB_CONFIGURED=0

    if [[ "${DETECTED_BOOTLOADER}" != "grub" ]]; then
        step_info "GRUB bootloader not detected on this system. Skipping GRUB theming."
        return 0
    fi

    if ! ask_confirm "Do you want to install the upstream HyperFluent GRUB theme?" "y"; then
        step_info "HyperFluent GRUB theming skipped by user."
        return 0
    fi

    local script_root
    script_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." 2>/dev/null && pwd -P)"
    local hyperfluent_src="${script_root}/themes/grub/hyperfluent/arch"

    if [[ ! -d "${hyperfluent_src}" ]]; then
        step_warn "HyperFluent Arch theme directory not found. Skipping."
        return 0
    fi

    # 1. Back up /etc/default/grub
    if [[ ! -f /etc/default/grub ]]; then
        step_warn "GRUB defaults not found. Leaving bootloader configuration unchanged."
        return 0
    fi
    local defaults_backup="/etc/default/grub.bak-nexora-$(date +%Y%m%d%H%M%S)"
    sudo cp /etc/default/grub "${defaults_backup}"

    # 2. Deploy Theme to /boot/grub/themes/hyperfluent
    step_info "Deploying HyperFluent theme to /boot/grub/themes/hyperfluent/..."
    sudo mkdir -p /boot/grub/themes/hyperfluent
    sudo cp -r "${hyperfluent_src}"/* /boot/grub/themes/hyperfluent/

    # 3. Synchronize Initial Wallpaper as background.png
    step_info "Generating boot-compatible background.png..."
    local tmp_bg
    tmp_bg="$(mktemp --suffix=.png)"
    if ! python3 - "${script_root}/assets/wallpapers/wallpaperflare.com_wallpaper(22).jpg" "${tmp_bg}" <<'PY'
import sys
from PIL import Image
with Image.open(sys.argv[1]) as image:
    image = image.convert("RGB")
    image.thumbnail((3840, 2160))
    image.save(sys.argv[2], "PNG")
PY
    then
        rm -f -- "${tmp_bg}"
        step_error "Failed to convert the GRUB wallpaper. Check python-pillow."
        return 1
    fi

    if [[ -f "${tmp_bg}" ]]; then
        sudo cp "${tmp_bg}" /boot/grub/themes/hyperfluent/background.png
        rm -f -- "${tmp_bg}"
    fi

    # 4. Configure /etc/default/grub
    step_info "Configuring GRUB_THEME in /etc/default/grub..."
    if grep -q "^GRUB_THEME=" /etc/default/grub; then
        sudo sed -i 's|^GRUB_THEME=.*|GRUB_THEME="/boot/grub/themes/hyperfluent/theme.txt"|' /etc/default/grub
    else
        echo 'GRUB_THEME="/boot/grub/themes/hyperfluent/theme.txt"' | sudo tee -a /etc/default/grub >/dev/null
    fi
    configure_grub_menu_defaults /etc/default/grub

    # 5. Safe GRUB Config Regeneration (Only done on initial install)
    step_info "Generating grub.cfg..."
    if generate_and_publish_grub_config /boot/grub/grub.cfg /etc/default/grub "${defaults_backup}"; then
        export GRUB_CONFIGURED=1
        step_success "HyperFluent GRUB theme installed successfully"
        step_info "Note: Future wallpaper changes update background.png directly without requiring grub-mkconfig."
    else
        return 1
    fi
}
