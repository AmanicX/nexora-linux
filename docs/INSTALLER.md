# Nexora v2.4 desktop installer

Nexora configures an existing x86_64 Arch installation. It does not create
an ISO, partition disks, install a base OS, or replace the bootloader.

## Entry points

- `install.sh`: piped bootstrap or local checkout detection; requires Git.
- `setup.sh`: forwards CLI arguments to `bin/nexora-installer`.
- `bin/nexora-installer`: loads the shared library and runs `modules/00`–`14`.

Run as a regular sudo-capable user, not through `sudo ./setup.sh`.

```bash
./setup.sh --help
./setup.sh
```

Options: `--yes`/`-y`, `--skip-update`, `--skip-backup`,
`--all-wallpapers`, `--help`/`-h`.
`--yes` selects recommended choices; it does not bypass sudo authentication.
`--skip-update` assumes the machine is already fully upgraded. Partial Arch
upgrades are not supported.

## Pipeline

1. Detect distribution, architecture, GPU, bootloader, and display manager.
2. Offer independent configuration snapshots and write a manifest.
3. Upgrade the system and install base build tools unless skipped.
4. Detect or build paru (or yay), then offer a browser.
5. Install the desktop stack, Luciole (AUR `luciole-git` unless an official
   `luciole` package exists), Python/Pillow, fonts, and greeter dependencies.
   NVIDIA DKMS installation is opt-in, including in `--yes` mode: confirm
   GPU support first. Matching headers are required for each installed kernel;
   unsuccessful DKMS builds abort setup before configuration deployment.
6. Validate staged Niri settings before deploying Niri, Noctalia, Kitty,
   LazyVim, GTK, and Fastfetch settings. Existing
   files are overwritten; declining backup does not protect them.
7. Install keybind, restore, and browser helpers and generate the overlay data.
8. Offer SDDM switching and SilentSDDM theming. Select `configs/nexora.conf` in
   theme metadata; only wallpaper settings differ from the upstream preset.
9. Offer HyperFluent theming only if GRUB is already detected. Back up GRUB
   defaults and stage generated configuration before replacing `grub.cfg`.
   Require nonempty output and a successful `grub-script-check`; restore
   defaults on staging, generation, validation or final rename failure.
10. Skip Plymouth because this release ships no Eva splash theme.
11. Offer the full wallpaper set (approximately 827 MB); declining installs
    only the default. The one-command bootstrap fetches only the default
    until full download is requested. Install the restricted wallpaper helper,
    replace the old broad sudoers rule, validate the new per-user rule with
    `visudo`, and enable the watcher.
12. Offer the optional Eva AI app.
    Fresh AppImage downloads resolve the latest official x86_64 release asset,
    require its SHA-256 digest, and validate the executable header before
    atomically publishing the file. Existing files are not overwritten.
13. Enable services. A consented display-manager switch takes effect at the
    next boot without stopping the current session.
14. Run every final check, summarize results, and return failure if required
    checks fail. Declined optional themes are not required checks.

Logs: `~/.local/state/nexora/install-*.log`.
Backups and rollback limits: [RESTORATION.md](RESTORATION.md).
Existing installations: [SECURITY.md](SECURITY.md).

## Validation

```bash
python3 -m unittest discover -s tests -v
niri validate -c configs/niri/config.kdl
```

The suite uses temporary directories and stubbed privileged boundaries. It
does not install packages, alter services, or modify the host bootloader.
Pillow and Niri are required for the image and real-config regression tests.
Before deploying to a real workstation, test a complete install and reboot
in a disposable Arch VM. NVIDIA/Intel hardware and system-specific service
conflicts require separate validation.

The AUR helper is built in a private temporary directory, cleaned on success
or failure. AUR build scripts still execute as your user; review and trust
their upstream sources before installation. Compatibility links preserve
existing unrelated helpers, and the shipped Niri startup uses the canonical
`nexora-keybinds-start` command.

Keyboard-only conflict-dialog tests (requires Qt 6 Quick Test):

```bash
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
  /usr/lib/qt6/bin/qmltestrunner -input tests/qml
```

Use the Qt **6** runner; an unqualified `qmltestrunner` may select Qt 5.
These tests exercise the actual dialog component without a compositor.
The full layer-shell overlay still requires a Wayland session to validate.

Keybind editor transactions use an advisory lock to exclude another Eva edit.
The editor rechecks both the binding file and main configuration after
validation. Validation times out after 15 seconds; reload IPC after 5 seconds.
A reload failure is reported as an unconfirmed reload of an already-saved
edit, not as a failed save. Cache-write rollback preserves externally changed
files and points to the pre-edit backup instead of overwriting those changes.
These checks cannot lock arbitrary third-party editors or make multiple files
crash-atomic; inspect reported recovery paths if another application edits
configuration concurrently.
