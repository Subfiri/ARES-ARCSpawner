# ARES ARC Spawner

Lightweight, stdlib-only Web UI for spawning and despawning ARCs in **ARES-Server** raids via `ARES-Host`'s operator command API (`POST /admin/command`). Zero third-party Python dependencies.

## Features

- **21 official ARCs** (`Ares.Structs.Game.Enemies.Arcs.All`) with category filters, search, spawn cost lookup (`arc-spawn-costs.json`), and live command preview
- **RU / EN language toggle** (persisted in `localStorage`)
- **Configurable spawn distance** sent as the 3rd argument (`spawn-arc <arc> <player> <distance-metres>`) by default
- **Local & remote modes** (loopback `127.0.0.1` via `ares-host.conf` or remote VPN/forwarded port with operator token stored locally in `arc_spawner_settings.json`, gitignored)
- **F5-safe auto-close**: the local server exits cleanly when you close the app window, while surviving page refreshes
- **Optional ARC preview icons** loaded from `./icons/` (not committed to git)

## Quick Start

1. Download the optional ARC preview images (21/21 matched from [arcraiders.wiki/wiki/ARC](https://arcraiders.wiki/wiki/ARC)):

   ```powershell
   python download_icons.py
   ```

   By default this downloads the pre-packaged archive from [Google Drive](https://drive.google.com/file/d/1YO-6GJddTP-X_qwg5UmsiW_3XTEaGrNw/view) and unpacks into `./icons/`. You can also pull straight from the wiki with:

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
