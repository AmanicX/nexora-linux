#!/usr/bin/env bash
# ==============================================================================
#  [03] AUR Helper Management (paru / yay)
# ==============================================================================

set -Eeuo pipefail

is_helper_functional() {
    local helper="$1"
    command -v "${helper}" >/dev/null 2>&1 && "${helper}" --version >/dev/null 2>&1
}

run_aur_helper() {
    step_header 4 14 "AUR Helper Selection & Verification"

    AUR_HELPER=""

    # 1. Detect Existing Functional Helpers (prefer paru, keep yay support)
    if is_helper_functional paru; then
        AUR_HELPER="paru"
        step_success "Found active and functional AUR helper: paru ($(paru --version | head -n1))"
    elif is_helper_functional yay; then
        AUR_HELPER="yay"
        step_success "Found active and functional AUR helper: yay ($(yay --version | head -n1))"
    fi

    # 2. If neither is installed, prompt user choice
    if [[ -z "${AUR_HELPER}" ]]; then
        step_info "No functioning AUR helper detected."
        printf "  Choose your preferred AUR helper:\n"
        printf "    1) paru (Recommended - Rust-based pacman wrapper, rich interactive search)\n"
        printf "    2) yay (fast, stable, widely supported)\n"
        
        local choice="1"
        if [[ "${OPT_NON_INTERACTIVE:-0}" != "1" ]]; then
            printf "  Selection [1/2, default 1]: "
            read -r choice </dev/tty || choice="1"
        fi

        local target_helper="paru"
        [[ "${choice}" == "2" ]] && target_helper="yay"

        step_info "Installing ${target_helper}-bin from AUR..."
        if (
            build_dir="$(mktemp -d "${TMPDIR:-/tmp}/nexora-${target_helper}.XXXXXXXX")" || exit 1
            trap 'rm -rf -- "${build_dir}"' EXIT
            trap 'exit 130' INT
            trap 'exit 143' TERM
            git clone --depth 1 "https://aur.archlinux.org/${target_helper}-bin.git" "${build_dir}/repo" || exit 1
            cd -- "${build_dir}/repo" || exit 1
            makepkg -si --noconfirm || exit 1
        ); then
            AUR_HELPER="${target_helper}"
            step_success "${target_helper} installed successfully"
        else
            step_error "Failed to build or install ${target_helper}-bin from AUR."
            exit 1
        fi
    fi

    # 3. Final verification
    if ! is_helper_functional "${AUR_HELPER}"; then
        step_error "AUR helper '${AUR_HELPER}' failed verification. Please check your pacman/libalpm versions."
        exit 1
    fi

    export AUR_HELPER
    step_success "AUR helper ready: ${AUR_HELPER}"
}
