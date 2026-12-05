# Backup and Restoration Guide

Nexora offers timestamped backups of the desktop configuration directories
listed in `modules/01-backup.sh`. Backups are enabled by default but can be
declined or disabled with `--skip-backup`.

---

## Location of Backups

Backups are stored in:
```
~/nexora_backups/backup_YYYYMMDD_HHMMSS_XXXXXX/
```
The interactive menu also lists existing `~/eva_backups` from earlier installs;
it does not move or rewrite those snapshots.

Each backup directory contains:
- `config/`: Copies of `~/.config/` items (Niri, Noctalia, Kitty, Oh My Posh, Neovim, GTK, Quickshell, etc.)
- `state/`: Copies of `~/.local/state/noctalia`
- `system/`: Copies of `/etc/sddm.conf` and `/etc/default/grub`
- `manifest.txt`: List of all archived files with timestamps

---

## How to Restore

To restore previous configurations at any time, run:

```bash
nexora-restore
```

The interactive menu will display all available backups. Select your desired backup number and confirm to restore.

Symlinked directories and nested files are copied as independent contents.
Restoring produces ordinary directories, not the original symlink layout.
One snapshot's saved user configurations are restored together; there is no
per-component selection menu.

Restoration stages **all** saved components before replacing any live
configuration. A copy failure leaves the current configurations unchanged.
If a replacement fails, the utility attempts to roll back components already
switched. Concurrent restorations are refused.

Previous configurations are retained in private `.nexora-restore.XXXXXXXX`
directories beside their destinations, under `~/.config/` or
`~/.local/state/`. The utility prints these paths. Each `previous` entry is
the configuration from before restoration; `failed-new`, when present, is a
replacement moved aside during rollback. Retain these until the restored
desktop has been checked. A relative symlink retained as `previous` may only
resolve correctly after it is moved back to its original location.

This is not a crash-atomic filesystem transaction: power loss or `SIGKILL`
can interrupt the multi-directory switch. The original backup and retained
previous entries provide manual recovery paths. If automatic rollback fails,
the utility reports the relevant paths and exits unsuccessfully.

`system/` files are reference copies only. `nexora-restore` does not automatically
restore GRUB, SDDM drop-ins, sudoers, installed packages, or service enablement.
It is not a full-system rollback. Review system changes separately.
