# ARES ARC Spawner

Lightweight, stdlib-only Web UI for spawning and despawning ARCs in **ARES-Server** raids via `ARES-Host`'s operator command API (`POST /admin/command`). Zero third-party Python dependencies.

## Features

- **21 official ARCs** (`Ares.Structs.Game.Enemies.Arcs.All`) grouped by the 5 [arcraiders.wiki/wiki/ARC](https://arcraiders.wiki/wiki/ARC) sections:
  - **Flying (Small)** (`5`): Wasp, Hornet, Firefly, Snitch, Spotter
  - **Flying (Large)** (`1`): Rocketeer
  - **Ground (Small)** (`9`): Skulker, Pop, Fireball, Tick, Comet, Surveyor, Shredder, Turret, Sentinel
  - **Ground (Large)** (`4`): Leaper, Bastion, Bombardier, Bully
  - **Giant ARC** (`2`): Queen, Matriarch
- **White class emblem badges** (`Combat Drone`, `Reconnaissance Drone`, `Hover Drone`, `Ball`, `Turret`, `Quadruped`, `Hexapod`) displayed in the top-right corner of each card and side preview with RU/EN tooltips
- **RU / EN language toggle** (persisted in `localStorage`)
- **Configurable spawn distance** sent as the 3rd argument (`spawn-arc <arc> <player> <distance-metres>`) by default
- **Distance presets & keyboard shortcuts** — quick distance presets (`5/10/20/50 m`) and keyboard shortcuts (`/` to search & `Esc` to clear/close).
- **Local & remote modes** (loopback `127.0.0.1` via `ares-host.conf` or remote VPN/forwarded port with operator token stored locally in `arc_spawner_settings.json`, gitignored)
- **F5-safe auto-close**: the local server exits cleanly when you close the app window, while surviving page refreshes
- **Optional ARC preview photos & class icons** loaded from `./icons/` and `./icons/classes/` (not committed to git)

## Quick Start

1. Download the optional ARC preview images and white class emblem icons (21/21 previews + 21/21 class icons from [arcraiders.wiki/wiki/ARC](https://arcraiders.wiki/wiki/ARC)):

   ```powershell
   python download_icons.py
   ```

   By default this downloads the pre-packaged archive from [Google Drive](https://drive.google.com/file/d/18KBdOtsDU39wkddyTKUyoKWAGykyEGHG/view) and unpacks into `./icons/` and `./icons/classes/`. You can also pull straight from the wiki with:

   ```powershell
   python download_icons.py --source wiki
   ```

2. Run `START_ARC_SPAWNER.bat` (or `python arc_spawner.py`).

## CLI Flags

- `--host 127.0.0.1` — bind address (default `127.0.0.1`)
- `--port 18182` — web UI port (default `18182`)
- `--no-browser` — do not launch Edge/browser window
- `--no-auto-close` — keep running even after the browser tab closes
- `--self-test` — run built-in parser and HTTP smoke tests

## Hygiene

No game assets, wiki images, tokens, secrets, or server settings are committed to this repository. Keep `arc_spawner_settings.json` and `icons/` local (both are listed in `.gitignore`).
