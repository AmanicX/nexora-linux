#!/usr/bin/env bash
# ==============================================================================
#  [05] Desktop Package Installation (Pacman & AUR)
# ==============================================================================

set -Eeuo pipefail

nvidia_kernel_headers() {
    local modules_dir="${1:-/usr/lib/modules}" file base count=0
    for file in "${modules_dir}"/*/pkgbase; do
        [[ -f "${file}" ]] || continue
        read -r base < "${file}" || [[ -n "${base}" ]]
        if [[ ! "${base}" =~ ^[a-zA-Z0-9][a-zA-Z0-9._+-]*$ ]]; then
            step_error "Invalid kernel package name in ${file}."
            return 1
        fi
        if ! pacman -Qq "${base}" >/dev/null 2>&1; then
            continue
        fi
        if ! pacman -Qq "${base}-headers" >/dev/null 2>&1 &&
           ! pacman -Si "${base}-headers" >/dev/null 2>&1; then
            step_error "Install matching ${base}-headers before enabling NVIDIA DKMS."
            return 1
        fi
        printf '%s\n' "${base}-headers"
        count=$((count + 1))
    done
    if (( count == 0 )); then
        step_error "No installed kernel packages detected; configure NVIDIA and matching headers manually."
        return 1
    fi
}

verify_nvidia_modules() {
    local modules_dir="${1:-/usr/lib/modules}" file base version status count=0
    if ! status="$(dkms status)"; then
        step_error "Could not inspect NVIDIA DKMS build status."
        return 1
    fi
    for file in "${modules_dir}"/*/pkgbase; do
        [[ -f "${file}" ]] || continue
        read -r base < "${file}" || [[ -n "${base}" ]]
        pacman -Qq "${base}" >/dev/null 2>&1 || continue
        version="$(basename -- "$(dirname -- "${file}")")"
        if ! awk -F', ' -v version="${version}" \
            '$1 ~ /^nvidia\// && $2 == version && /: installed$/ {ok=1} END {exit !ok}' <<< "${status}"; then
            step_error "NVIDIA DKMS module is not installed for ${version}. Do not reboot until the build is repaired."
            return 1
        fi
        count=$((count + 1))
    done
    (( count > 0 ))
}

install_optional_spotify() {
    if pacman -Qq spotify >/dev/null 2>&1; then
        step_info "Spotify is already installed."
        return 0
    fi
    if ! ask_confirm "Install Spotify (proprietary music player)?" "n"; then
        step_info "Spotify installation skipped."
        return 0
    fi
    if pacman -Si spotify >/dev/null 2>&1; then
        sudo pacman -S --needed --noconfirm spotify
    else
        "${AUR_HELPER}" -S --needed --noconfirm spotify
    fi
    step_success "Spotify installed"
}

install_optional_winexe_runners() {
    local mode="${OPT_WINDOWS_RUNNERS:-}"
    local repo_root="${SCRIPT_DIR:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." 2>/dev/null && pwd -P)}"
    local backend_py="${repo_root}/configs/noctalia/plugins/apex/winexe/backend.py"

    if [[ -z "${mode}" ]]; then
        if [[ "${OPT_NON_INTERACTIVE:-0}" == "1" ]]; then
            mode="now"
        else
            printf "\n  Windows app runners (Wine + standalone Proton via umu-launcher):\n"
            printf "    1) Install now (installs wine, umu-launcher, and downloads ~700 MB GE-Proton + Steam Linux Runtime)\n"
            printf "    2) Install later (on-demand when you first use /packager install winexe)\n"
            local choice="1"
            printf "  Selection [1-2, default 1]: "
            if [[ -r /dev/tty ]]; then
                read -r choice </dev/tty || choice="1"
            fi
            case "${choice}" in
                2|later|n|N|no|NO) mode="later" ;;
                *) mode="now" ;;
            esac
        fi
    fi

    if [[ "${mode}" == "later" ]]; then
        step_info "Windows app runners deferred — you can install Wine or Proton anytime from /packager install winexe."
        return 0
    fi

    local runner_pkgs=()
    local has_umu_repo=0
    local pkg
    for pkg in wine umu-launcher; do
        if pacman -Si "${pkg}" >/dev/null 2>&1; then
            runner_pkgs+=("${pkg}")
            [[ "${pkg}" == "umu-launcher" ]] && has_umu_repo=1
        fi
    done
    if [[ ${#runner_pkgs[@]} -gt 0 ]]; then
        step_info "Installing Windows app runners via pacman: ${runner_pkgs[*]}..."
        sudo pacman -S --needed --noconfirm "${runner_pkgs[@]}"
    fi
    if [[ "${has_umu_repo}" -eq 0 ]] && ! command -v umu-run >/dev/null 2>&1 && [[ -n "${AUR_HELPER:-}" ]]; then
        step_info "Installing umu-launcher via ${AUR_HELPER}..."
        "${AUR_HELPER}" -S --needed --noconfirm umu-launcher
    fi

    if command -v umu-run >/dev/null 2>&1 && [[ -f "${backend_py}" ]]; then
        step_info "Setting up standalone Proton runtime (GE-Proton + Steam Linux Runtime, ~700 MB one-time download)..."
        if python3 "${backend_py}" --setup-proton; then
            step_success "Wine and standalone Proton runtime are ready"
        else
            step_warn "Proton runtime download did not finish; partial progress is cached and will resume on first Proton launch."
        fi
    else
        step_warn "umu-run not available after install; standalone Proton can still be set up later via /packager install winexe."
    fi
}

configure_legacy_nvidia_580xx() {
    # Older NVIDIA GPUs require the AUR-only 580xx DKMS driver. Appends the
    # legacy driver packages to the caller's aur_packages array.
    if ! command -v "${AUR_HELPER}" >/dev/null 2>&1; then
        step_error "AUR helper '${AUR_HELPER}' is required for nvidia-580xx-dkms but is not available."
        return 1
    fi
    step_info "Selecting legacy 580xx NVIDIA driver from the AUR..."
    aur_packages+=(nvidia-580xx-dkms nvidia-580xx-utils)
    if pacman -Si lib32-nvidia-utils >/dev/null 2>&1; then
        aur_packages+=(lib32-nvidia-580xx-utils)
    fi
}

install_nexora_shell() {
    local repo="${NEXORA_SHELL_REPO:-https://github.com/AmanicX/nexora-shell.git}"
    local ref="${NEXORA_SHELL_REF:-v0.2.1}"
    local build_root="${NEXORA_SHELL_SRC_DIR:-${HOME}/.cache/nexora-shell-src}"
    local build_deps=(
        meson ninja pkgconf wayland-protocols
        cairo curl fontconfig freetype2 git glib2 harfbuzz hicolor-icon-theme
        jemalloc libglvnd libical libjxl libpipewire libqalculate librsvg
        libsecret libsndfile libsodium libwebp libwireplumber libxkbcommon
        libxml2 md4c pam polkit pango sdbus-cpp tomlplusplus wayland
        nlohmann-json stb
    )

    step_info "Installing Nexora Shell build and runtime dependencies..."
    sudo pacman -S --needed --noconfirm "${build_deps[@]}"

    if [[ -d "${build_root}/.git" ]]; then
        step_info "Updating Nexora Shell source (${ref})..."
        git -C "${build_root}" fetch --depth 1 origin "${ref}"
        git -C "${build_root}" checkout --force FETCH_HEAD
    else
        rm -rf "${build_root}"
        step_info "Cloning Nexora Shell (${ref}) from ${repo}..."
        git clone --depth 1 --branch "${ref}" "${repo}" "${build_root}"
    fi

    step_info "Building Nexora Shell from source..."
    if [[ -d "${build_root}/build-release" ]]; then
        meson setup --reconfigure "${build_root}/build-release" "${build_root}" \
            --prefix=/usr/local -Dbuildtype=release -Dtests=disabled
    else
        meson setup "${build_root}/build-release" "${build_root}" \
            --prefix=/usr/local -Dbuildtype=release -Dtests=disabled
    fi
    meson compile -C "${build_root}/build-release" noctalia noctalia-pam-helper
    sudo meson install -C "${build_root}/build-release" --no-rebuild
    sudo ln -sfn /usr/local/bin/noctalia /usr/local/bin/nexora-shell

    if pacman -Q noctalia >/dev/null 2>&1; then
        step_info "Removing stock noctalia package (keeping shared runtime libraries)..."
        sudo pacman -R --noconfirm noctalia
    fi
    step_success "Nexora Shell installed to /usr/local/bin/nexora-shell"
}

read_gpu_choice() {
    local choice="4"
    if [[ -r /dev/tty ]]; then
        read -r choice </dev/tty || choice="4"
    fi
    printf '%s\n' "${choice}"
}

select_gpu_vendor() {
    # Explicitly ask for the GPU vendor instead of guessing from lspci.
    # Sets SELECTED_GPU_VENDOR to intel|amd|nvidia|none.
    # OPT_GPU_VENDOR can supply a non-interactive override with the same values.
    SELECTED_GPU_VENDOR="none"
    if [[ -n "${OPT_GPU_VENDOR:-}" ]]; then
        case "${OPT_GPU_VENDOR,,}" in
            intel|amd|nvidia|none)
                SELECTED_GPU_VENDOR="${OPT_GPU_VENDOR,,}"
                return 0
                ;;
            *)
                step_error "Invalid OPT_GPU_VENDOR '${OPT_GPU_VENDOR}' (expected intel, amd, nvidia, or none)."
                return 1
                ;;
        esac
    fi
    if [[ "${OPT_NON_INTERACTIVE:-0}" == "1" ]]; then
        return 0
    fi

    printf "\n  Select your GPU vendor for driver packages:\n"
    printf "    1) Intel\n"
    printf "    2) AMD\n"
    printf "    3) NVIDIA\n"
    printf "    4) None / unsure (skip vendor drivers)\n"
    local choice
    printf "  Selection [1-4, default 4]: "
    choice="$(read_gpu_choice)"
    case "${choice,,}" in
        1|intel) SELECTED_GPU_VENDOR="intel" ;;
        2|amd) SELECTED_GPU_VENDOR="amd" ;;
        3|nvidia) SELECTED_GPU_VENDOR="nvidia" ;;
        *) SELECTED_GPU_VENDOR="none" ;;
    esac
}

run_desktop_packages() {
    step_header 6 14 "Core Desktop Packages & Dependencies"
    export INSTALL_NVIDIA_DKMS=0
    local -a aur_packages=()

    # 1. Base Desktop & Wayland Packages (Arch Official Repositories)
    local pacman_packages=(
        # Compositor & Display Server
        niri
        xorg-server
        xorg-xwayland
        xdg-desktop-portal-gnome
        xdg-desktop-portal-gtk
        xdg-utils
        xdg-user-dirs
        polkit-gnome
        wl-clipboard
        grim
        slurp
        
        # Qt6 Stack for Noctalia & Quickshell
        qt6-declarative
        qt6-svg
        qt6-wayland
        qt6-5compat
        qt6-virtualkeyboard
        qt6-multimedia-ffmpeg
        qt6-imageformats

        # Terminal, Shell & Modern CLI Utilities
        kitty
        zsh
        zsh-autosuggestions
        zsh-syntax-highlighting
        fastfetch
        btop
        ripgrep
        fd
        fzf
        bat
        eza
        zoxide
        jq

        # Developer Stack
        neovim
        tree-sitter-cli
        lazygit
        python
        python-pillow
        python-gobject
        gtk4
        librsvg

        # Audio, Media & Utilities
        pipewire
        pipewire-pulse
        pipewire-alsa
        pipewire-jack
        wireplumber
        pavucontrol
        playerctl
        brightnessctl
        gnome-text-editor
        gnome-calculator
        loupe
        mpv
        file-roller
        gnome-disk-utility
        power-profiles-daemon
        upower
        bluez
        bluez-utils
        networkmanager

        # Fonts & Theming
        ttf-jetbrains-mono-nerd
        noto-fonts
        noto-fonts-cjk
        noto-fonts-emoji
        ttf-liberation
        adw-gtk-theme
        papirus-icon-theme

        # System & Boot
        sddm
        grub
        os-prober
        plymouth
    )

    # 2. GPU Driver Additions based on User Selection
    select_gpu_vendor || return 1
    local gpu_vendor="${SELECTED_GPU_VENDOR}"
    if [[ "${gpu_vendor}" == "amd" ]]; then
        step_info "Configuring AMD Radeon graphics packages..."
        pacman_packages+=(vulkan-radeon libva-utils)
        # Add 32-bit driver if multilib is available
        if pacman -Si lib32-vulkan-radeon >/dev/null 2>&1; then
            pacman_packages+=(lib32-vulkan-radeon)
        fi
    elif [[ "${gpu_vendor}" == "intel" ]]; then
        step_info "Configuring Intel graphics packages..."
        pacman_packages+=(vulkan-intel intel-media-driver)
        if pacman -Si lib32-vulkan-intel >/dev/null 2>&1; then
            pacman_packages+=(lib32-vulkan-intel)
        fi
    elif [[ "${gpu_vendor}" == "nvidia" ]]; then
        step_info "NVIDIA GPU selected."
        local driver=nvidia-dkms headers
        if ! pacman -Si "${driver}" >/dev/null 2>&1; then
            driver=nvidia-open-dkms
        fi
        step_warn "Current repository NVIDIA drivers do not support every GPU generation. Legacy GTX 10 series or older GPUs need the 580xx AUR driver."
        if ask_confirm "Do you have a legacy NVIDIA GTX 10 series or older GPU?" "n"; then
            if ! headers="$(nvidia_kernel_headers)"; then
                return 1
            fi
            local -a header_packages=()
            mapfile -t header_packages <<< "${headers}"
            configure_legacy_nvidia_580xx || return 1
            export INSTALL_NVIDIA_DKMS=1
            pacman_packages+=(egl-wayland "${header_packages[@]}")
        elif ask_confirm "Install ${driver} only if it supports your GPU (otherwise keep your current driver)?" "n"; then
            if ! headers="$(nvidia_kernel_headers)"; then
                return 1
            fi
            local -a header_packages=()
            mapfile -t header_packages <<< "${headers}"
            pacman_packages+=("${driver}" nvidia-utils egl-wayland "${header_packages[@]}")
            export INSTALL_NVIDIA_DKMS=1
            if pacman -Si lib32-nvidia-utils >/dev/null 2>&1; then
                pacman_packages+=(lib32-nvidia-utils)
            fi
        fi
    fi

    step_info "Installing official repository packages via pacman..."
    sudo pacman -S --needed --noconfirm "${pacman_packages[@]}"
    if [[ "${INSTALL_NVIDIA_DKMS:-0}" == 1 ]]; then
        verify_nvidia_modules || return 1
    fi
    step_success "Official repository packages installed"

    # 3. AUR Packages (Quickshell, Luciole, xwayland-satellite, oh-my-posh, matugen)
    # Check if packages are in official repos (e.g. quickshell might be in extra on newer Arch)
    for pkg in quickshell xwayland-satellite matugen oh-my-posh-bin; do
        if pacman -Si "${pkg}" >/dev/null 2>&1; then
            step_info "Installing ${pkg} from official repositories..."
            sudo pacman -S --needed --noconfirm "${pkg}"
        else
            aur_packages+=("${pkg}")
        fi
    done

    # Luciole is currently distributed as luciole-git in the AUR. Prefer
    # a stable official package if Arch provides one in the future.
    if pacman -Si luciole >/dev/null 2>&1; then
        sudo pacman -S --needed --noconfirm luciole
    else
        aur_packages+=(luciole-git)
    fi

    if [[ ${#aur_packages[@]} -gt 0 ]]; then
        step_info "Installing AUR packages via ${AUR_HELPER}: ${aur_packages[*]}..."
        "${AUR_HELPER}" -S --needed --noconfirm "${aur_packages[@]}"
    fi

    install_nexora_shell
    install_optional_winexe_runners
    install_optional_spotify
    step_success "All desktop packages and dependencies are installed"
}
