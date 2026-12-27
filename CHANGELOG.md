# Changelog

## v3.2.1 — Per-app shortcut reminders and runner choice

- Offer a launcher again after reopening an executable that was run without
  saving a shortcut; keep the app launching directly when no runner choice is
  needed. A per-app checkbox can permanently silence the shortcut reminder.
- When both Wine and Proton are available, let the user pick for each launch
  until they explicitly set a default runner for that executable. Keep that
  default independent of the shortcut reminder.
- Re-offer shortcuts for apps first run under v3.2.0 without disturbing their
  existing prefix or launcher.

## v3.2.0 — Open Windows executables from the file manager

- Register a desktop `.exe` handler for DOS/PE MIME types without replacing
  another handler already selected by the user. Launch subsequent opens of the
  same executable directly through its remembered Wine or Proton runner.
- Offer first-run installation of umu-launcher and an explicitly approved
  download of GE-Proton and the Steam Linux Runtime. Reuse per-app prefixes.
- After starting a new executable, offer an optional application launcher.
  Choose a local PNG, search Iconify's Simple Icons/Lucide collections, use
  an extracted icon, or select the generic icon.
- Detect newly installed executables in setup's prefix and require a choice
  before creating an installed-app launcher; allow a manual browse when the
  installer does not place its executable in the expected locations.

## v3.1.7 — Live pacman download and dependency progress

- Read pacman's own terminal transfer updates rather than trying to inspect
  archives inside its private `alpm` download directory. Show live estimated
  bytes and the changing transfer count; pulse when pacman has not reported
  a usable percentage instead of displaying a false 0%.
- Show completed package installation steps, including dependencies, once
  installation begins. During the download phase, say installation is waiting
  for downloads rather than leaving an unexplained 0-of-1 app counter.

## v3.1.6 — Install Windows runners without an executable

- Answer pacman's confirmation non-interactively after the user approves Wine
  or umu-launcher in the graphical dialog. Do not let a hidden `[Y/n]` prompt
  stall the install; authentication still uses the graphical polkit agent.
- Allow GE-Proton and the Steam Linux Runtime to be downloaded from the
  Windows app popup before choosing an `.exe`. The large runtime download
  remains a separate, explicit approval after installing umu-launcher.

## v3.1.5 — Accurate download progress and mouse acceleration choice

- Exclude complete archives and resumed bytes present before the install from
  the new-download counter; show "already cached" when nothing needs fetching.
- Show post-transaction hook activity instead of leaving the popup stuck on a
  download phase after the package is installed.
- Keep privileged pacman running under the backend's lock until it exits:
  closing the popup cannot safely cancel an active root-owned transaction.
- Ask during desktop setup whether to disable physical mouse acceleration.
  Default (also with `--yes`) is Niri's flat profile; declining explicitly
  selects adaptive. Touchpad settings are unchanged.

## v3.1.4 — Repo download progress and package sizes

- Show per-app official-repository download and installed size without
  descriptions; dependencies can add to both totals. AUR source/build sizes
  remain unavailable before a build.
- Plan repo downloads read-only through pacman, then show a separate bar for
  observed package-archive bytes and file counts in pacman's cache (including
  dependencies). Keep the installed-app progress bar separate. When a download
  total cannot be measured, pulse rather than inventing a percentage.
- Cover offline cache-byte progress, metadata, and popup states in tests.

## v3.1.3 — Theme-aware packager popup

- Use the active shell accent, surface, and foreground for new popups, buttons,
  and progress bars; follow generated GTK palette changes while open.
- Remove the popup's own border so compositor decorations are not doubled.

## v3.1.2 — Flat package list and reliable Enter

- Show repo/AUR package names directly on the popup surface, scrolling only
  when the selection is long.
- Capture Enter before a focused Cancel button can activate; preserve web-app
  name-field focus behavior and add keyboard regression tests.

## v3.1.1 — Cleaner packager popup and measured install progress

- Replace crowded package metadata with a scrollable names-only selection.
- Show **Installed X of Y apps** and a percentage derived from completed selected
  package steps; pulse while download/build progress is unknown, and reach 100%
  only on successful completion. Never label unknown downloads as completed.
- Read all package-manager output (including logs over 8 KiB) so progress
  updates are not lost. Cover progress parsing, UI counts, and completion in
  offline regression tests.

## v3.1.0 — Major packager upgrade and installation popup design

- Redesign the centered package confirmation popup with package descriptions,
  versions, official-repo download sizes, activity phases, Enter confirmation,
  and a three-second success state with notification. Authentication remains in
  Nexora Shell's secure polkit panel; the installer matches its 480px width.
- Install up to 20 official or AUR packages in one transaction. Search and press
  Enter to **select** packages without opening the installer; keep searching,
  remove selections or clear the list, then explicitly choose **Install selected**
  to open confirmation. Quoted batch names remain supported.
- Run AUR builds headlessly instead of opening Kitty; show indeterminate
  progress rather than an invented percentage. Add backend, popup, and
  launcher-selection regression tests.
- Nexora Shell stays at v0.2.1 because v0.3 is not yet published upstream.

## v3.0.9 — Interactive GPU vendor selection & legacy GTX 10-series prompt

- Remove automatic `lspci` GPU vendor detection from `modules/00-detect.sh` and
  replace it with an explicit choice in `modules/05-desktop-packages.sh`:
  `1) Intel`, `2) AMD`, `3) NVIDIA`, `4) None / unsure (skip vendor drivers)`.
  `OPT_GPU_VENDOR` provides a non-interactive override; `--yes` defaults to
  skipping vendor drivers.
- When NVIDIA is selected, ask whether the GPU is a legacy **GTX 10 series or
  older** model. If yes, install the AUR-only `nvidia-580xx-dkms`,
  `nvidia-580xx-utils` (and `lib32-nvidia-580xx-utils` when multilib is
  available) instead of the official `nvidia-dkms`/`nvidia-utils` packages.
  Kernel-header and DKMS build verification still apply. Newer NVIDIA GPUs keep
  the existing official driver confirmation and checks.
- Add regression tests for interactive vendor selection, non-interactive
  defaults, AMD/Intel package branches, and the GTX 10-series 580xx AUR path.

## v3.0.8 — Multi-OS GRUB detection, legacy NVIDIA 580xx support & paru default

- Add `configure_grub_menu_defaults` in `modules/09-grub.sh`: install `os-prober`
  when missing, enable `GRUB_DISABLE_OS_PROBER=false`, disable recovery entries
  and submenus, and set `GRUB_TIMEOUT=5` idempotently before regenerating
  `grub.cfg`. Harden temporary background cleanup with `rm -f --`.
- Add opt-in legacy NVIDIA 580xx AUR driver support in
  `modules/05-desktop-packages.sh` (`nvidia-580xx-dkms`, `nvidia-580xx-utils`,
  plus `lib32-nvidia-580xx-utils` with multilib) for older GPUs unsupported by
  current official `nvidia-dkms`. The legacy branch skips conflicting official
  NVIDIA driver packages while preserving kernel-header and DKMS build checks.
- Prefer and default to `paru` in `modules/03-aur-helper.sh` (option 1), while
  continuing to detect and support `yay` (option 2).
- Add regression tests covering GRUB menu defaults, `os-prober` installation,
  paru preference, and the legacy 580xx AUR driver branch.

## v3.0.7 — Keybind Cheatsheet redesign & live shell theme sync

- Add live Nexora Shell color palette synchronization for the Quickshell
  keybind cheatsheet (`configs/quickshell/keybinds/theme_sync.py`), resolving
  community, built-in, wallpaper Material You, and custom themes in both dark
  and light modes into `~/.config/quickshell/keybinds/theme.json`.
- Watch `~/.local/state/noctalia/settings.toml` and `theme.json` directly in
  `shell.qml` (and sync via `nexora-wallpaper-sync`, `nexora-keybinds-start`,
  `nexora-keybinds-toggle`, and `modules/07-keybind-popup.sh`) so changing the
  shell theme smoothly recolors the cheatsheet immediately.
- Redesign `shell.qml` and `ConflictDialog.qml` as a translucent two-pane
  glassmorphic command palette with a vertical category sidebar rail, live
  per-category match counts, `Tab`/`Shift+Tab` category cycling, tactile
  beveled keycaps with accent-tinted modifiers, Nerd Font iconography, slim
  styled scrollbar, and floating frosted capture & conflict modals.
- Fix `Qt.Key_AsciiGrave` → `Qt.Key_QuoteLeft` in `shell.qml` and fall back to
  `eva-keybinds-manager` cleanly when `nexora-keybinds-manager` is absent.

## v3.0.6 — Standalone Proton (umu-launcher), auto-detection & shared saves

- Add **Standalone Proton** (`umu-launcher` / `umu-run` + `GE-Proton`, no Steam
  required) alongside **Wine** in `/packager install winexe` with automatic
  runner recommendation (`Auto / Wine / Proton` toggle): recommends Wine for
  lightweight utilities and Proton for DirectX/Vulkan/3D/game-engine apps.
- Keep Wine and Proton system prefixes isolated while linking `AppData`,
  `Documents`, `Saved Games`, and `Public/Documents` to a single per-app
  `shared-data/` store so saves stay intact and shared when switching runners;
  re-selecting an existing app updates its shortcut in place (including cleanly
  replacing legacy `eva-winexe` shortcuts).
- Add a native **First-Time Proton Setup** popup explaining missing components
  and showing live download progress, speed, and ETA; download `GE-Proton`
  directly via GitHub release redirects (bypassing `api.github.com` rate
  limits) with SHA512 verification and HTTP `Range` resume, and handle
  `umu-run createprefix` cleanly.
- Add an optional **Install now or later** prompt for Wine + standalone Proton
  during first-time Nexora setup (`modules/05-desktop-packages.sh`, plus
  `--with-windows-runners` / `--skip-windows-runners` in `bin/nexora-installer`
  and `--setup-proton` CLI mode in `winexe/backend.py`).
- Fix `winexe/window.py` removal argument handling (`remove` / `--remove`) and
  make the popups resizable so wrapped status messages never clip buttons.

## v3.0.5 — Persistent display scale & auto-location weather

- Pin installer to **Nexora Shell `v0.2.1`**, which atomically saves Monitor tab
  display scale overrides to `~/.config/niri/outputs-scale.kdl` so scale changes
  persist across Niri restarts and reboots.
- Ship `configs/niri/outputs-scale.kdl` and include it from `configs/niri/config.kdl`.
- Enable `[location] auto_locate = true` by default in `configs/noctalia/settings.toml`
  so weather resolves and displays automatically on fresh installs.

## v3.0.4 — Pacman ILoveCandy option

- Enable `Color` and add `ILoveCandy` under `[options]` in `/etc/pacman.conf`
  idempotently during system setup (`modules/02-system-update.sh`), with unit
  test coverage.

## v3.0.3 — Nexora Shell v0.2 (Greeter lock screen & Monitor display scale)

- Update installer to build **Nexora Shell v0.2** (`AmanicX/nexora-shell` tag `v0.2`).
- Two-step Nexora Greeter-styled Wayland lock screen (`ext-session-lock-v1`):
  heavily blurred clock/date cover screen that smoothly crossfades (60fps GPU
  blur transition + ease-in/out slide) into the avatar/password area while
  unblurring the wallpaper; automatically matches active greeter alignment
  (`Default`, `Default Left`/`Rei`/`Silvia`, `Default Right`/`Ken`), keeps the
  media player card, and shows bottom-right power controls only.
- Add Display Scale (`75%`–`200%`) slider and quick-preset buttons with smooth
  eased scaling and automatic Control Center re-centering in the Monitor tab.

## v3.0.2 — Nexora Greeter (SDDM) live theme sync

- Curate `/customization greeter` to 6 presets: `Default`, `Default Left`,
  `Default Right`, and the 3 animated presets (`Rei`, `Ken`, `Silvia`).
- Automatically synchronize the active Nexora Shell color palette (community,
  built-in, and wallpaper-derived schemes in dark or light mode) to Default
  Nexora Greeter layouts, including menu popups, tooltips, and the on-screen
  keyboard, via the restricted `nexora-wallpaper-install greeter-theme` helper
  and live watcher.
- Keep animated presets (`Rei`, `Ken`, `Silvia`) protected from shell theme
  overwrites while syncing their still frames to desktop & GRUB and offering an
  optional shell color-match prompt on selection.
- Rename user-facing "SilentSDDM" labels to **Nexora Greeter (SDDM)** while
  preserving `/usr/share/sddm/themes/silent` path compatibility.

## v3.0.1 — Nexora Shell v0.1 integration

- Build and install **Nexora Shell v0.1** (`AmanicX/nexora-shell`, forked from
  Noctalia v5.6.0) to `/usr/local/bin/nexora-shell` (with `/usr/local/bin/noctalia`
  compatibility) instead of the upstream `noctalia` package.
- Update Niri startup (`config.kdl`), all 23 shell keybinds (`keybinds.kdl`),
  and post-install verification (`14-verify.sh`) to use `nexora-shell` directly.
- Keep existing Noctalia profile, state, and custom provider paths compatible;
  when upgrading an existing system, remove only the stock `noctalia` package
  without stripping shared runtime libraries.

## v3 — Nexora major rebrand

- Rename the desktop installer, commands, service, SDDM preset, backup location,
  web pages and desktop artwork to Nexora (`AmanicX/nexora-linux`). Upgrade
  existing installations by reviewing backups and rerunning `./setup.sh`;
  a Git pull alone does not replace installed commands, services or sudoers rules.
- Preserve Eva AI Studio as a separate optional application. Existing Eva
  backups remain restorable, managed web shortcuts migrate with backups, and
  managed Windows app shortcuts remain removable without deleting Wine data.
- Keep the existing desktop palette and the Spotify install prompt defaulting
  to No; the Spotify frameless shim remains opt-in.

## v2.6.3 — Greeter avatar synchronization

- Sync the Noctalia shell profile picture to the matching SilentSDDM user avatar whenever it changes. Upgrade the wallpaper helper, user service and restricted sudoers rule to enable automatic updates.

## v2.6.2 — Launcher and customization providers

- Group Windows app creation/removal under `/packager install winexe` and `/packager remove winexe`; replace the standalone `/greeter` and `/winexe` launcher prefixes with `/customization greeter` and `/customization terminal`. Browse, preview, and explicitly choose packaged Oh My Posh themes for new Zsh sessions.
- Ask Niri clients to omit redundant client-side titlebars where supported; apps that draw their own frames remain app-specific.
- Add a tested Spotify-only frameless CEF shim source and version-guarded launcher; the user-local override is opt-in, not installed on other systems.
- Offer Spotify as an optional installer package with a No default.
- Launch package-manager web apps in the default browser: app mode for Chromium-family browsers, normal windows for others. Back up and migrate only provider-owned shortcuts; abandon the incompatible WebKit renderer and its prewarm service.
- To upgrade an existing installation, run `bin/eva-noctalia-package-manager-install` and restart Noctalia. The terminal selector updates only Eva's original Zsh prompt block; custom Zsh configs need to reference `~/.config/ohmyposh/current.omp.json` explicitly. Existing browser and Wine data are preserved.

## v2.6.1 — Windows launcher fixes

- Fix live `/winexe` registration: enabling the plugin in `config.toml` alone did not enable it in Noctalia's separate runtime plugin state.
- Split the provider into `/winexe add` and `/winexe remove`. Removal lists only managed shortcuts and leaves the original executable and Wine prefix (including saves) untouched.
- Close the add/remove confirmation popup after a successful operation, while keeping failed operations open for correction. Float the dialog under Niri rather than tiling it across the screen.
- Route `/winexe` executable and icon selection through Luciole's FileChooser portal on Niri. Keep Nautilus installed as a transitive dependency of the GNOME portal rather than breaking Niri's portal stack.

## v2.6

- Add `/winexe` to select and test-run a Windows `.exe` with detected system or user-local Wine. A separate prefix is prepared per app; only the user's explicit success confirmation unlocks name/icon editing and launcher creation.
- Generate persistent XDG desktop entries with the tested Wine executable and prefix. Suggest a name from the file and extract a PNG icon from embedded resources when `wrestool` is available; support a custom PNG or generic fallback.
- Offer Arch Wine installation only after explicit approval; keep `.exe` files at their original paths and never silently install application-specific dependencies.

## v2.5 — Greeter presets and unified package launcher

### Added
- Preview and select all 16 SilentSDDM presets from `/greeter`. Non-animated
  previews show the current desktop wallpaper without changing the login theme.
- Offer an optional match to the closest installed Noctalia palette when
  selecting eligible presets. Rei, Ken, and Silvia keep moving greeter
  backgrounds while their still frames sync to desktop and GRUB.
- Require explicit confirmation and a root-owned, fixed-preset helper to
  apply a greeter theme.

### Changed
- Replace `/install` and `/remove` with `/packager`, with Install and Remove
  options followed by the existing package categories.

### Fixed
- Include explicitly installed AUR/foreign packages without desktop entries
  in Remove, while leaving automatically installed dependencies out.
- Keep animated greeter backgrounds when the desktop wallpaper changes; sync
  the matching still frame to GRUB instead.

## v2.4 — AUR helper compatibility

### Changed
- AUR installs accept confirmation menus automatically and skip PKGBUILD
  review. The terminal remains for password entry; untrusted AUR build scripts
  are no longer paused for inspection.
- Detect `paru` or `yay` for AUR search and installation, with helper-specific
  noninteractive menu flags. Prefer `paru` when both are installed; clearly
  report when neither is available.

## v2.3 — Noctalia launcher package manager

### Added
- Bundle `/install` and `/remove` providers for Noctalia's launcher. Search
  official repositories, the AUR, terminal apps, and managed web apps; list
  installed desktop apps and terminal apps for removal.
- Add a movable, solid, accent-bordered GTK confirmation/progress window.
  Authenticate official package operations through Noctalia's polkit agent;
  retain interactive terminal-based PKGBUILD review for AUR installs.
- Create Helium web-app launchers with safely fetched site favicons, optional
  custom icons, and managed-only removal. Fall back to a browser icon when
  no usable favicon is available.
- Add an idempotent Noctalia plugin installer for the normal user profile,
  with isolated backend and deployment tests.

### Changed
- Remove packages with `pacman -Rns`, including unused dependencies and
  saved package config files. Cancellation is a request, not a rollback
  of an already started pacman transaction.
- Install the required GTK and Python GObject packages during desktop setup.

## v2.2 — Optional wallpapers and desktop refresh

### Added
- Ship the portable Zsh/Oh My Posh 1_shell setup, start Zsh in Kitty,
  and preserve existing user Zsh files during installation.
- Include the current raster wallpaper collection and use the Oasis Abyss
  Noctalia palette with the current wallpaper as the install default.
- Make the full wallpaper download opt-in during one-command installation;
  the default download includes only the active wallpaper.
- Replace Nautilus with Luciole as the installed file manager and
  `Super + E` shortcut; use the upstream `luciole-git` AUR package when
  no official Arch package is available.

### Fixed
- Keep the active GRUB configuration when staging, generation, syntax checks
  or final publication fails; restore defaults and clean temporary output.
- Serialize keybind edits, bound validation/reload time, preserve external edits
  after cache failures, and prevent backup symlinks overwriting unrelated files.
- Stage all restored configurations before replacement, roll back failed
  switches, retain previous configurations, and refuse concurrent restores.
- Detect active/selected display managers rather than installed binaries;
  preserve the running session and report failed rollback honestly.
- Require matching kernel headers and successful NVIDIA DKMS builds; keep
  driver changes opt-in for hardware compatibility.
- Resolve versioned Eva AppImages, verify upstream SHA-256 digests, reject
  corrupt downloads, and preserve existing files and unrelated compatibility helpers.
- Parse multiline keybindings, comments, and raw strings; reject stale overlay
  edits, preserve CRLF files, and prevent commented includes bypassing validation.
- Make shortcut conflict resolution keyboard-operable with safe initial focus.
- Prefer the last-selected wallpaper, tolerate malformed wallpaper settings,
  and align wallpaper-derived theme defaults.
- Validate staged Niri configuration before overwriting the live configuration;
  explicitly install XDG utilities and UPower.

## v2.1 — Security and reliability

### Security

- Replace the all-user passwordless `cp` wildcard with an installing-user-only
  grant for a root-owned, isolated helper with two fixed image destinations.
- Convert images without root privileges; pass bounded image bytes on stdin.
  Reject symlink destinations and writable directory chains; replace images
  atomically without shared predictable temporary files.
- Remove the legacy broad sudoers rule when the new wallpaper module runs.
  Existing installations must follow [the upgrade instructions](docs/SECURITY.md).

### Fixed

- Keep `curl … | bash` reading the installer rather than terminal input.
- Complete all final verification checks instead of exiting after the first
  post-increment; report required failures with a nonzero exit status.
- Snapshot symlinked dotfile contents into private, independent backup folders.
- Install the missing restore/browser helpers and repair the browser shortcut.
- Build SilentSDDM's wallpaper preset from the shipped default and select it
  in theme metadata.
- Install Pillow and the missing X11/Qt greeter dependencies.
- Stage GRUB configuration before replacing the active file; restore defaults
  if generation fails.
- Report failed wallpaper synchronization instead of always returning success;
  retry watcher failures and skip unconfigured optional themes.
- Leave Plymouth unchanged when no Eva splash assets are available.
- Respect display-manager consent, avoid stopping the active session, and
  restore the previous manager if SDDM enablement fails.
- Make shortcut Replace disable the old assignment; preserve Swap, reject
  stale targets, validate staged edits, and roll back cache-write failures.
- Remove personal wallpaper/monitor defaults and hidden writes into the
  developer's AstraOS checkout.

### Documentation and verification

- Correct fullscreen, floating, and workspace shortcuts.
- Replace obsolete ISO installer documentation with the actual desktop setup
  workflow, security upgrade steps, and restoration boundaries.
- Add isolated regression tests and publish the v2.1 overview and release notes.
- Full privileged installation, reboot, and GPU-specific testing remain
  separate Arch VM/hardware checks.
