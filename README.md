<h1 align="center">✦ Nexora v3.2.1</h1>

<p align="center">
  <strong>A script-based desktop setup installer transforming Arch Linux into an elegant, high-performance Wayland environment.</strong>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://archlinux.org"><img src="https://img.shields.io/badge/Platform-Arch%20Linux%20%7C%20x86__64-brightgreen.svg" alt="Platform"></a>
  <a href="https://github.com/YaLixDee/niri"><img src="https://img.shields.io/badge/Compositor-Niri%2026.04-orange.svg" alt="Compositor"></a>
  <a href="https://github.com/AmanicX/nexora-shell"><img src="https://img.shields.io/badge/Shell-Nexora%20Shell%20v0.2-purple.svg" alt="Desktop Shell"></a>
  <a href="https://amanicx.github.io/nexora-linux/"><img src="https://img.shields.io/badge/Website-amanicx.github.io%2Fnexora--linux-crimson.svg" alt="Official Website"></a>
</p>

<p align="center">
  <img src="assets/screenshots/desktop-v2-stable.png" alt="Nexora desktop running Niri and Noctalia" width="95%" style="border-radius: 12px; box-shadow: 0 10px 30px rgba(0,0,0,0.5);" />
</p>

---

## ✦ Overview

**Nexora is NOT an ISO.** It is a modular, script-based desktop setup installer.

**v3.2.1 remembers each app's shortcut and runner preferences:** If you run an
`.exe` without saving a launcher, reopening it offers a shortcut again after
starting the app. Check **Never ask about a shortcut for this app again** to
stop those offers. When Wine and Proton are both installed, choose either for
this run; check **Always use this runner for this app** to make later
double-clicks use it without asking. These preferences are independent.

**v3.2.0 opens Windows `.exe` files by double-click:** The desktop installer
registers Nexora as the default `.exe` handler when no other app is already
chosen. The first time you open a file, choose a runner and approve installing
umu-launcher and downloading its Proton runtime if needed. Run the app, then
optionally create a launcher with its extracted icon, your own PNG, an Iconify
search result, or a generic icon. Setup programs offer newly installed apps
found inside their Windows prefix (or a file chooser); select the real app
instead of saving a shortcut to setup. Later double-clicks of the same file
launch directly. No Noctalia winexe popup is needed to start an `.exe`.
Shortcuts created this way appear under `/winexe` → **Remove Windows app**;
removing one keeps the `.exe` and its saved data.
Existing `.exe` file associations remain untouched; choose **Run Windows app
with Nexora** in your file manager's Open With menu if another handler is set.
Existing installs can enable the handler with
`bin/nexora-noctalia-package-manager-install` from the updated checkout.

**v3.1.7 shows live repo transfer and dependency progress:** The packager reads
pacman's transfer percentage and file count directly, since its private
download staging directory cannot be inspected by the popup. Downloaded bytes
are approximate from pacman's percentage; the bar pulses when no live
percentage is available. Once installation begins, the second bar counts
completed package steps, including dependencies.

**v3.1.6 fixes Windows runner installation without selecting an `.exe`:**
Select Proton or Wine in `/packager install winexe` and approve its system
package installation in the graphical dialog; pacman no longer waits on a
hidden `[Y/n]` prompt. After installing umu-launcher, **Download Proton
runtime** installs GE-Proton and the Steam Linux Runtime without requiring an
`.exe`, with separate confirmation for the larger download.

**v3.1.5 corrects download progress and adds a mouse choice:** Already-cached
package archives no longer appear as new downloads. The installer asks whether
to disable physical mouse acceleration; Yes is the default, including in
non-interactive installs. No keeps adaptive acceleration. Touchpads are not
changed.

**v3.1.4 adds repo download progress and package sizes:** The popup shows
selected package names and, for
official-repo packages, their download and installed sizes (dependencies may
add more). It separately shows observed downloaded bytes for repo package
archives; AUR source download/build sizes remain unknown until build.
Complete cached archives and previously downloaded resume bytes are excluded
from the new-download counter. Once pacman starts, wait for it to finish before
closing the popup; terminating only its authorization wrapper could leave a
privileged install running without progress tracking.

**v3.1.3 follows the active shell accent:** The packager popup uses the shell
surface and accent for its buttons and progress bar, without its own border.

**v3.1.2 refines selection and Enter behavior:** Package names sit on the popup
background; Enter confirms instead of activating a focused Cancel button.

**v3.1.1 simplifies the installation popup and adds measured progress:**
Only selected package names appear in the popup. During installation it shows
the number of selected apps completed and the corresponding percentage; while
downloading or building, the bar stays active without inventing download counts.

**v3.1.0 upgrades the packager and its installation popup:**
Search official or AUR packages, press Enter to add each result to a selection,
then choose **Install selected** to open the confirmation popup. Enter on a search
result alone never installs it. Review versions, descriptions, and official-repo
download sizes; the popup shows authentication and build activity, followed by
a three-second success state. Batch installs support up to 20 packages.
Nexora Shell remains pinned to v0.2.1 until a v0.3 release is published.

**v3.0.9 asks for your GPU vendor instead of guessing:**
During desktop package installation you choose **Intel, AMD, NVIDIA, or None**
explicitly (automatic `lspci` vendor detection was removed). Choosing NVIDIA
now asks whether you have a **legacy GTX 10 series or older GPU**; answering
yes installs the AUR-only **580xx driver** (`nvidia-580xx-dkms`,
`nvidia-580xx-utils`, and `lib32-nvidia-580xx-utils` with multilib) instead of
the conflicting official driver, while still verifying matching kernel headers
and DKMS module builds. For newer NVIDIA GPUs, the official driver prompt and
build checks remain unchanged.

**v3.0.8 improves multi-OS booting, legacy NVIDIA support, and AUR defaults:**
The GRUB setup now installs `os-prober` when missing and idempotently enables
OS detection (`GRUB_DISABLE_OS_PROBER=false`), disables recovery and submenus,
and sets a 5-second menu timeout so Windows and other Linux installations are
discovered automatically. `paru` is now the preferred and default AUR helper,
with `yay` still fully supported and detected.

**v3.0.7 redesigns the Keybind Cheatsheet with live Nexora Shell color theme sync:**
The Quickshell keybind cheatsheet (`Super + Shift + /`) now automatically syncs its
full color palette (community, built-in, wallpaper Material You, and custom themes
in both dark and light mode) live with Nexora Shell. Features a redesigned translucent
two-pane command-palette layout that showcases Niri's frosted glass blur, a vertical
category rail with Nerd Font icons and live match counts, tactile beveled keycaps
with accent-tinted modifiers, keyboard category cycling (`Tab`/`Shift+Tab`), and
floating frosted key-capture and conflict-resolution modals.

**v3.0.6 adds Standalone Proton alongside Wine with auto-detection & shared saves:**
`/packager install winexe` now supports **Wine** (lightweight Windows utilities) and
**Standalone Proton** (`umu-launcher` / `umu-run` + `GE-Proton`, no Steam required)
for DirectX/3D/game-engine apps, with automatic runner recommendation and manual
`Auto / Wine / Proton` switching. Switching an app between Wine and Proton keeps
system prefixes isolated while sharing `AppData`, `Documents`, `Saved Games`, and
`Public/Documents` via a single per-app `shared-data/` folder and replacing the
existing shortcut in place. First-time Proton setup shows a native progress & ETA
popup (downloading `GE-Proton` directly from GitHub releases with SHA512
verification and HTTP `Range` resume, avoiding GitHub API rate limits), and the
main installer now offers an **Install now or later** option for Wine + Proton
(`--with-windows-runners` / `--skip-windows-runners`).

**v3.0.3 upgrades to Nexora Shell v0.2:** Adds the two-step Nexora Greeter-styled
lock screen (with 60fps GPU blur crossfade, greeter-aligned left/right/center
layout, side-by-side circular avatar, media player tile, and bottom-right power
controls) and a `75%`–`200%` Display Scale slider + quick presets in the Control
Center Monitor tab.

**v3.0.2 integrates Nexora Greeter (SDDM) with Nexora Shell themes:** Trims
`/customization greeter` to 6 presets (`Default`, `Default Left`, `Default Right`,
plus animated `Rei`, `Ken`, and `Silvia`). Default layouts automatically sync
colors live from your active Nexora Shell palette (including popups and the
on-screen keyboard) alongside wallpaper sync; animated presets keep their own
moving background and colors, still sync their still frame to desktop & GRUB,
and offer an optional shell color match on selection.

**v3.0.1 switches the desktop shell to Nexora Shell v0.1:** Setup now builds
and installs [`AmanicX/nexora-shell`](https://github.com/AmanicX/nexora-shell)
(forked from Noctalia v5.6.0, keeping full profile and plugin compatibility) to
`/usr/local/bin/nexora-shell` and updates Niri startup and shell keybinds to
target `nexora-shell` directly.

**v3 is the Nexora rebrand:** The installer, command-line tools, service,
wallpaper and greeter assets, documentation and website now use Nexora names.
Previous Eva backups remain accessible through `nexora-restore`; managed web
shortcuts migrate, and managed Windows shortcuts remain removable. Eva AI
Studio is a separate optional application and keeps its own name. See
[Upgrading from Eva Linux](#upgrading-from-eva-linux) before rerunning setup.

**v2.6.3:** Your Noctalia profile picture now syncs to the SilentSDDM
greeter automatically. Existing installs need the restricted helper upgrade
described under [Greeter profile picture](#2-noctalia-5-desktop-shell).

**v2.6.2:** Windows apps now live under `/packager install winexe` and
`/packager remove winexe`. Greeter presets moved to `/customization greeter`;
`/customization terminal` previews and selects installed Oh My Posh themes.
Web apps use the default browser. See [CHANGELOG.md](CHANGELOG.md) for the
complete release notes and upgrade details.

**v2.6 introduced Windows app support**, which tests a Windows `.exe` under Wine before
creating an app-launcher shortcut. It detects system and user-local Wine, asks
before installing Wine on Arch, and requires you to confirm that the test
worked. The `.exe` and its adjacent files must remain in their original place.

**v2.6.1 fixes:** Windows app install and removal add and remove managed shortcuts; removal keeps the
original `.exe` and Wine saves. The dialogs float and close on success, and
the executable/icon pickers use Luciole's file-chooser portal on Niri.
Nautilus remains installed as a dependency of the GNOME portal. See
[the workflow](docs/winexe-v2.6.md).

**v2.5 added greeter preset previews and selection, and consolidated package
management under `/packager`.** AUR installs support both `paru` and `yay`;
removal uses `pacman -Rns`. The wallpaper, desktop theme, Zsh prompt, and
Luciole additions remain included. See [CHANGELOG.md](CHANGELOG.md) for details.

> **Existing v2.0 installations:** Updating Git alone does not replace installed
> helpers or sudoers files. Remove the old wallpaper rule before using sync
> again; follow the [security upgrade instructions](docs/SECURITY.md).

### Upgrading from v2.0–v2.4

1. Save your files and review [backup and restore limits](docs/RESTORATION.md).
   The installer offers a desktop configuration backup; it is not a full-system
   rollback. Back up personal dotfiles and wallpapers separately.
2. If upgrading from v2.0, follow [the wallpaper security upgrade](docs/SECURITY.md)
   to remove the old passwordless `cp` rule before using wallpaper sync.
3. Re-run the current installer using the one-command option below, or check out
   the latest source and run `./setup.sh`. A Git update alone does not replace installed
   binaries, sudoers rules, services, or desktop configuration.
4. Keep the backup prompt enabled. Setup replaces shipped desktop configs,
   including Niri keybinds and Kitty settings. It preserves an existing
   `~/.zshrc` and does not uninstall Nautilus or Dolphin if already present.
   `Super + E` now opens Luciole; your existing file manager remains available.
5. Log out and back in after setup. Check `Super + E`, `Super + Enter`, the
    wallpaper picker, and the installer verification summary. On a fresh Arch
    install, test boot and login before relying on the machine.

If you only want the launcher features on an existing Nexora desktop, run
`./bin/nexora-noctalia-package-manager-install` and restart Noctalia. The script
preserves an unrelated existing Noctalia plugin registry and asks you to merge
it manually. Web apps use the default browser; official operations use the
Noctalia polkit agent, while AUR installation requires `paru` or `yay`.

`/customization greeter view` previews all 16 SilentSDDM presets without changing the login
screen; non-animated previews use your current Noctalia wallpaper.
`/customization greeter select` opens a separate confirmation window. Default layouts
and color presets sync your desktop wallpaper to SDDM and GRUB. Rei, Ken, and
Silvia retain their greeter videos while their still frames go to desktop and
GRUB. Eligible color presets offer an *optional* match to the closest installed
Noctalia community palette. Existing Eva installations should rerun
`./setup.sh` after reviewing backups, so the root-owned selector, new preset,
restricted helper and watcher service are installed together before using
**Apply**. This does not select a preset automatically.

Luciole currently comes from the `luciole-git` AUR package when no official
`luciole` package exists. It is a developing upstream project; review the AUR
build script before installing it.

> **Official Website:** For interactive screenshots, system documentation, and architecture overviews, visit [amanicx.github.io/nexora-linux](https://amanicx.github.io/nexora-linux/).

Nexora transforms any compatible, minimal or existing **Arch Linux** installation into a cohesive, developer-grade desktop featuring:
- **Niri Compositor:** An infinite, scrollable-tiling Wayland window manager built with smooth physics and zero screen tearing.
- **Noctalia 5 Shell:** A modern QML desktop shell providing an interactive capsule top bar, system control center, and dynamic theming.
- **Interactive Keybind Overlay:** A native Wayland cheatsheet and live shortcut editor (`Super + Shift + /`) with real-time conflict detection and sandbox validation.
- **Kitty Terminal & LazyVim:** GPU-accelerated terminal paired with a full-featured Neovim development environment.
- **Zsh & Oh My Posh:** Kitty starts Zsh with the 1_shell prompt, completion, history, autosuggestions, and syntax highlighting. A fresh `~/.zshrc` is installed only when absent; existing shell files stay untouched. Add personal aliases to `~/.zshrc.local`.
- **Wallpapers & Theme:** Selects the Oasis Abyss community palette and current wallpaper by default. The one-command bootstrap fetches only that wallpaper; optionally fetch and install all 374 bundled wallpapers (roughly 827 MB). A standard full Git clone downloads all wallpapers regardless of installer choice.
- **Greeter Presets:** Preview or select any of 16 [SilentSDDM](https://github.com/uiriansan/SilentSDDM) presets; [HyperFluent](https://github.com/Coopydood/HyperFluent-GRUB-Theme) GRUB and the desktop follow the selected preset's wallpaper rules.
- **Automated Wallpaper Synchronization:** For non-animated presets, changing your desktop wallpaper in Noctalia updates SDDM and GRUB without running `grub-mkconfig`. Rei, Ken, and Silvia keep their greeter videos and use their bundled still frames on desktop and GRUB.
- **Greeter profile picture:** The Noctalia wallpaper watcher copies your chosen `[shell] avatar_path` into SilentSDDM's account avatar when it changes. The image is cropped to a square 256px PNG; no private home-directory access is granted to SDDM. For an existing Eva installation, review your backups and rerun `./setup.sh` from the renamed repository to install the Nexora helper, restricted sudoers rule, preset and service together. A changed avatar appears on the next greeter session.

### Upgrading from Eva Linux

The product name, installer commands, SDDM preset and wallpaper service are now
Nexora. If upgrading an existing Git checkout, update its remote to the
renamed repository:

```bash
git remote set-url origin git@github.com:AmanicX/nexora-linux.git
```

Save your personal files before running `./setup.sh`: it replaces the shipped
desktop configs. Existing `~/eva_backups` remain available through
`nexora-restore`; new snapshots go to `~/nexora_backups`. The wallpaper
module disables the old Eva watcher and removes only known old sudoers rules.
The optional Eva AI Studio app is unchanged.

---

## ✦ Key Features

### 1. Scrollable Tiling with Niri
- **Dynamic Columns:** Infinite horizontal desktop scrolling with column width presets (`33%`, `50%`, `66%`).
- **Hardware-Accelerated Blur:** Frosted glass blur behind overlays, popups, and floating windows.
- **Multi-Monitor:** Seamless workspace handling across multi-monitor setups.

### 2. Noctalia 5 Desktop Shell
- **Capsule Top Bar:** Clean top bar displaying launcher, wallpaper selector, active window title, clock, media widgets, and hardware stats.
- **Window decorations:** Niri requests no extra client-side titlebars when apps support it. Spotify's CEF titlebar needs a separate, optional shim (`configs/spotify/frameless.c` and `bin/nexora-spotify-frameless`), built against matching CEF headers. The launcher checks the CEF build ID before loading it and falls back to unmodified Spotify after an update; remove `~/.local/share/applications/spotify.desktop` to disable the override.
- **Optional Spotify:** The installer asks whether to install Spotify (default: No); accepting installs the package, not the CEF shim. The frameless shim is a separate, version-specific manual workaround.
- **Web apps:** `/packager install` launches sites with the user's default browser. Chromium-family browsers use `--app` mode; other browsers open the URL normally. Browser sessions, sign-ins, and extensions remain in that browser's profile. Chromium app windows may display a browser title bar; there is no general frameless tiled-window switch. Previously managed shortcuts are backed up as `.desktop.browser-backup` when migrated.
- **Control Center:** Unified panel for Wi-Fi, Bluetooth, Audio sinks, Night Light, Caffeine, and power modes.
- **Material You / Community Themes:** Oasis Abyss is the default community palette; wallpaper-derived colors remain available in Noctalia Settings.
- **Launcher package manager:** `/packager` offers Install (official, AUR, terminal, web, and Windows apps) and Remove (packages, terminal, web, and Windows apps). Use `/packager install winexe` to auto-detect Wine (lightweight apps) or Standalone Proton via `umu-launcher` (DirectX/3D/games, no Steam required), test an `.exe` with shared save data across runners, and confirm before creating or updating a launcher; `/packager remove winexe` removes only managed shortcuts, leaving executables and saved data untouched. Package removal uses `pacman -Rns`. For batch installation, search `/packager install repo vl`, press Enter on `vlc` to add it, search `firefox` and press Enter again, then choose **Install selected (2)** to open the confirmation popup. Selecting a search result never starts installation. This also works with AUR and terminal packages; you can remove individual selections or clear the list (up to 20 packages). Alternatively, type `/packager install repo "firefox" "vlc"` or `/packager install aur "package-one" "package-two"` and add the combined result. The popup lists the selected names and, for official-repo packages, their download and installed sizes (dependencies can add more); Enter confirms, then the graphical polkit agent asks for your password where needed. During repo installs, a separate download bar measures actual package-archive bytes observed in pacman's cache, including required dependencies; if pacman cannot provide a plan, it pulses instead. The install bar shows **Installed X of Y apps** with a percentage based on completed selected-app steps and reaches 100% only on success. AUR source download and installed sizes cannot reliably be determined before a build, so its download bar stays indeterminate. Success remains visible for three seconds with a notification; failures stay visible. AUR installs via `paru` or `yay` run headlessly, automatically accept prompts, and **skip PKGBUILD review**, so only install packages you trust. The separate secure polkit panel belongs to Nexora Shell and sets its own content-dependent height; the installer is centered and matches its 480px width without handling passwords itself. Web apps use the default browser. Reinstall the plugins with `bin/nexora-noctalia-package-manager-install`.
- **Customization:** `/customization greeter` previews and selects SilentSDDM presets. `/customization terminal preview` lists the installed [Oh My Posh themes](https://github.com/JanDeDobbeleer/oh-my-posh/tree/main/themes) and renders each prompt in Kitty without applying it; `/customization terminal select` opens a Preview/Apply confirmation. Apply changes the prompt in **new Zsh sessions** only. It requires Nexora's managed Zsh prompt block; the provider installer upgrades that exact block when present and never replaces an unrelated `~/.zshrc`. For a custom Zsh configuration, add `oh-my-posh init zsh --config "$HOME/.config/ohmyposh/current.omp.json"` yourself. Install the `oh-my-posh` package to obtain the bundled theme collection.

### 3. Native Keybind Cheatsheet & Live Editor
<p align="center">
  <img src="assets/screenshots/keybinds-popup.png" alt="Nexora Keybind Cheatsheet" width="85%" style="border-radius: 10px;" />
</p>

- **Shortcut:** Press `Super + Shift + /` anytime to toggle the cheatsheet overlay.
- **Live Theme Sync:** Automatically mirrors your active Nexora Shell palette (community, built-in, wallpaper Material You, or custom, dark or light mode) with smooth color transitions and translucent glass surfaces.
- **Two-Pane Navigation & Search:** Spotlight search bar with live match counters, a vertical category sidebar with per-category counts (`Tab` / `Shift+Tab` to cycle), and tactile 3D-beveled keycaps.
- **Interactive Editing:** Click any shortcut or press `Enter`, capture your new combination with compositor shortcuts safely inhibited, resolve conflicts (Replace or Swap) in a theme-synced modal, and apply changes live. The editor runs `niri validate` in a sandbox before saving to `~/.config/niri/keybinds.kdl`, automatically rolling back on error.

### 4. Restricted Wallpaper Synchronization
- The user-session watcher detects wallpaper changes made through Noctalia.
- **SilentSDDM:** Non-animated presets use `/usr/share/sddm/themes/silent/backgrounds/nexora-wallpaper.jpg`; the three animated presets retain their videos.
- **HyperFluent GRUB:** Updates `/boot/grub/themes/hyperfluent/background.png` with the desktop wallpaper or the selected animated preset's still frame. Wallpaper sync never runs `grub-mkconfig`; initial GRUB theme installation does.
- Images are converted as your user and passed as bytes to a fixed-destination helper. There is no passwordless general-purpose `cp` grant. Failed configured backends return an error; absent optional themes are skipped.

### 5. Robust Backup & Restoration
- By default, snapshots the listed desktop configurations in `~/nexora_backups/backup_YYYYMMDD_HHMMSS_XXXXXX/` with a manifest. Symlink contents are copied into independent snapshots.
- Run `nexora-restore` to choose a snapshot and restore its user configurations. System reference copies are not automatically restored; this is not a package or full-system rollback.

---

## ✦ Installation

### Requirements
- **Operating System:** Arch Linux or Arch-based distribution (rolling release).
- **Architecture:** `x86_64`.
- **Permissions:** Standard user with `sudo` privileges.
- **Connectivity:** Active internet connection.
- **Bootstrap tools:** `bash`, `curl`, and `git` (`sudo pacman -S --needed git curl`).
- **Before installing:** Review the scripts and back up important data. Setup changes packages, services, and existing desktop configuration; test first in an Arch VM.

### Method 1: Quick Bootstrap (Latest main)
One command does the full setup; you do not need to clone the repository first.
The bootstrap fetches the repository itself. Review the script before piping it
to Bash. This URL installs the current GitHub `main`:

```bash
curl -fsSL https://raw.githubusercontent.com/AmanicX/nexora-linux/main/install.sh | bash
```
To request the full wallpaper pack in the same one-line install:

```bash
curl -fsSL https://raw.githubusercontent.com/AmanicX/nexora-linux/main/install.sh | bash -s -- --all-wallpapers
```

The installer asks whether to fetch all wallpapers; declining keeps only the
default. For non-interactive installs, `--yes` keeps only the default unless
`--all-wallpapers` is also specified. A regular Git clone downloads all tracked
wallpapers before the installer runs; use the one-command bootstrap to avoid that.

### Method 2: Manual Git Installation
Clone the repository and run the setup script:

```bash
git clone https://github.com/AmanicX/nexora-linux.git
cd nexora-linux
./setup.sh
```

### Installer CLI Options
```bash
./setup.sh --help

Options:
  -y, --yes          Non-interactive mode (use recommended defaults for all prompts)
  --skip-update      Skip system update (pacman -Syu)
  --skip-backup      Skip configuration backup step
  --all-wallpapers   Download and install all wallpapers (~827 MB)
  -h, --help         Display usage information
```

`--yes` accepts recommended choices; sudo can still require authentication.
`--skip-update` assumes your package databases and system are already current.
NVIDIA DKMS setup is opt-in, even with `--yes`; confirm GPU/driver compatibility.
Matching kernel headers and successful module builds are checked before continuing.
Declining backup does not prevent existing configs from being overwritten.
See [docs/INSTALLER.md](docs/INSTALLER.md) for the current installer pipeline.

---

## ✦ Core Default Keybindings

| Shortcut | Action | Description |
|---|---|---|
| `Super + Shift + /` | **Keybind Cheatsheet** | Open the interactive shortcut overlay |
| `Super + Space` | **App Launcher** | Toggle Noctalia application menu |
| `Super + Alt + Space` | **Wallpaper Picker** | Open Noctalia wallpaper selector |
| `Super + Enter` | **Terminal** | Open Kitty GPU-accelerated terminal |
| `Super + B` | **Web Browser** | Launch default browser |
| `Super + E` | **File Manager** | Open Luciole |
| `Super + Q` | **Close Window** | Close the currently focused window |
| `Super + F` | **Maximize Column** | Toggle the focused column's maximized width |
| `Super + Shift + F` | **Fullscreen** | Toggle window fullscreen |
| `Super + Ctrl + V` | **Floating** | Toggle floating / tiling layout |
| `Alt + Tab` | **Window Switcher** | Open Wayland window switcher |
| `Print` | **Screenshot (Region)** | Interactive region selection screenshot |
| `Ctrl + Print` | **Screenshot (Full)** | Capture entire screen to `~/Pictures/Screenshots` |
| `Alt + Print` | **Screenshot (Window)** | Capture active window |
| `Super + 1–9` | **Workspaces** | Switch to workspace 1 through 9 |
| `Super + Shift + 1–9` | **Move Window** | Move one window to workspace 1 through 9 |
| `Super + Ctrl + 1–9` | **Move Column** | Move the whole column to workspace 1 through 9 |

---

## ✦ Optional Components

- **Eva Advanced AI Chatbot:** Multi-theme, memory-aware AI character and world chat studio. Can be installed during setup or skipped.
- **Browser Selection:** Choose between Firefox, Zen Browser, Brave, Chromium, Google Chrome, or Vivaldi during setup.
- **AUR Helper:** Automatic detection and selection between `yay` and `paru`.
- **Login and boot themes:** SDDM switching requires consent; the active session is not stopped. GRUB theming requires an existing GRUB installation. No Nexora Plymouth theme is shipped, so the existing splash is left unchanged.

## ✦ Validation

```bash
python3 -m unittest discover -s tests -v
niri validate -c configs/niri/config.kdl
```

The regression suite uses temporary homes and fake privileged commands; image
tests require Pillow. The isolated keybind tests use a real `niri validate`.
These checks do not replace a complete privileged installation and boot test
on your hardware.

Qt 6 keyboard-interaction tests and installer safety details:
[docs/INSTALLER.md](docs/INSTALLER.md). Keybind editing supports multiline
bindings, nested block comments and raw strings. Parser errors are reported;
advanced KDL constructs outside the supported subset must be edited manually.

---

## ✦ Upstream Attribution & Credits

Nexora is built upon exceptional projects by the open-source community:

- **[Niri](https://github.com/YaLixDee/niri)** by YaLixDee — Scrollable tiling Wayland compositor (GPL-3.0-or-later)
- **[Noctalia](https://github.com/noctalia-dev/noctalia)** by Clement Fombonne & team — Desktop shell environment (MIT)
- **[Quickshell](https://github.com/outfoxxed/quickshell)** by outfoxxed — Native Wayland QML toolkit (LGPL-3.0-only)
- **[SilentSDDM](https://github.com/uiriansan/SilentSDDM)** by uiriansan — Minimalist SDDM greeter (GPL-3.0-only)
- **[HyperFluent GRUB Theme](https://github.com/Coopydood/HyperFluent-GRUB-Theme)** by Coopydood — Modern GRUB theme (MIT)
- **[Kitty](https://github.com/kovidgoyal/kitty)** by Kovid Goyal — Fast GPU terminal (GPL-3.0-only)
- **[LazyVim](https://github.com/LazyVim/LazyVim)** by folke — Modular Neovim configuration (Apache-2.0)

---

## ✦ License

This project is licensed under the [MIT License](LICENSE).
Third-party themes and components retain their respective upstream licenses. See [CREDITS.md](CREDITS.md) for full details.
