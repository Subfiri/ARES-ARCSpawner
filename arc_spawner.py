# -*- coding: utf-8 -*-
"""
ARES-Server ARC Spawner (Web UI, stdlib-only, zero pip installs).
Follows the same local/remote HostAdminApi connection pattern as ARES-ItemGiver
(never leaks or hardcodes tokens).

Talks to ARES-Host's operator command API:
    POST http://127.0.0.1:<admin-port>/admin/command   (local mode)
    POST <remote-url>/admin/command                    (remote mode)
    Authorization: Bearer <token from session-control-token-file or remote settings>

Supported live commands:
    {"name": "raid", "arguments": ["list"]}
    {"name": "raid", "arguments": ["<matchId>", "players"]}
    {"name": "raid", "arguments": ["<matchId>", "spawn-arc", "<arcName>", "<player>", "<distance-metres>"]}
    {"name": "raid", "arguments": ["<matchId>", "despawn-arcs"]}
    {"name": "account", "arguments": ["list"]}
"""

from __future__ import annotations

import datetime
import json
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

TOOL_DIR = Path(__file__).resolve().parent
UI_HTML_FILE = TOOL_DIR / "ui.html"
SETTINGS_FILE = TOOL_DIR / "arc_spawner_settings.json"
ICONS_DIR = TOOL_DIR / "icons"
_ICON_EXTS = (".webp", ".png", ".jpg", ".jpeg")
_ICON_MIME = {
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
_SAFE_ICON_NAME_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}\.(?:webp|png|jpg|jpeg)$", re.IGNORECASE)


def find_arc_icon(arc_name: str, icons_dir: Path = ICONS_DIR) -> str:
    """Return icon filename inside icons_dir for arc_name, or empty string if absent."""
    if not icons_dir.is_dir():
        return ""
    for ext in _ICON_EXTS:
        cand = icons_dir / f"{arc_name}{ext}"
        if cand.is_file():
            return cand.name
    return ""


CLASSES_ICONS_DIR = ICONS_DIR / "classes"


def find_arc_class_icon(arc_name: str, classes_dir: Path = CLASSES_ICONS_DIR) -> str:
    """Return class emblem filename inside classes_dir for arc_name, or empty string if absent."""
    if not classes_dir.is_dir():
        return ""
    for ext in _ICON_EXTS:
        cand = classes_dir / f"{arc_name}{ext}"
        if cand.is_file():
            return cand.name
    return ""



def _pick_existing_path(candidates: Tuple[Path, ...], fallback: Path) -> Path:
    for cand in candidates:
        if cand.exists():
            return cand
    return fallback


GAMEDATA_DIR = _pick_existing_path(
    (
        TOOL_DIR.parent / "gamedata",
        TOOL_DIR.parent / "gamedata-catalog",
        Path(r"D:\ARES\gamedata-fresh"),
    ),
    Path(r"D:\ARES\gamedata-fresh"),
)
HOST_CONF_FILE = _pick_existing_path(
    (
        TOOL_DIR.parent / "host" / "ares-host.conf",
        Path(r"D:\ARES\out\host\ares-host.conf"),
    ),
    Path(r"D:\ARES\out\host\ares-host.conf"),
)
DEFAULT_TOKEN_FILE = _pick_existing_path(
    (
        TOOL_DIR.parent / "session-control-token.txt",
        Path(r"D:\ARES\session-control-token.txt"),
    ),
    Path(r"D:\ARES\session-control-token.txt"),
)
ARCS_CS_CANDIDATES = (
    TOOL_DIR.parent / "ARES-Server" / "Structs" / "src" / "Ares.Structs.Game" / "Enemies" / "Arcs.cs",
    Path(r"D:\ARES\ARES-Server\Structs\src\Ares.Structs.Game\Enemies\Arcs.cs"),
    Path(r"D:\ARES\main-clean\Structs\src\Ares.Structs.Game\Enemies\Arcs.cs"),
)

DEFAULT_ADMIN_PORT = 18082
DEFAULT_REMOTE_URL = f"http://127.0.0.1:{DEFAULT_ADMIN_PORT}"
DEFAULT_BIND_HOST = "127.0.0.1"
DEFAULT_WEB_PORT = 18182
DEFAULT_ACCOUNTS = ["raider", "raider2"]
MAX_SPAWN_QTY = 50
MIN_DISTANCE_M = 1.0
MAX_DISTANCE_M = 200.0
DEFAULT_DISTANCE_M = 5.0

EDGE_CANDIDATES = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]

_SAFE_ACCOUNT_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
_SAFE_RAID_ID_RE = re.compile(r"^[0-9A-Fa-f\-]{2,64}$")
_SAFE_ARC_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{1,32}$")
_RAID_LIST_RE = re.compile(
    r"^(?P<id>[0-9A-Fa-f\-]+|\(starting\))\s+slot\s+(?P<slot>\d+)\s+(?P<scenario>[^\s(]+)(?:\s+\((?P<condition>[^)]+)\))?\s+players:\s*(?P<players>.*)$"
)
_RAID_PLAYER_RE = re.compile(
    r"^(?P<uid>\d+)\s+(?P<name>\S+)\s+(?P<phase>\S+)\s+at\s+(?P<pos>\([^)]+\))\s+yaw\s+(?P<yaw>\S+)"
)

CATEGORIES = [
    "Все",
    "Малые летающие",
    "Крупные летающие",
    "Малые наземные",
    "Крупные наземные",
    "Гигантские",
]

# Official metadata for the 21 ARCs in Ares.Structs.Game.Enemies.Arcs.All
_ARC_META: Dict[str, Dict[str, str]] = {
    "Wasp": {
        "ru": "Оса",
        "category": "Малые летающие",
        "arcClass": "Combat Drone",
        "arcClassRu": "Боевой дрон",
        "desc": "Малый небронированный дрон, стреляющий лёгкими патронами. Редко летает в одиночку.",
        "enDesc": "A small unarmored drone that shoots light ammo at Raiders; rarely found alone.",
        "classHint": "C_LightDrone_02",
    },
    "Hornet": {
        "ru": "Шершень",
        "category": "Малые летающие",
        "arcClass": "Combat Drone",
        "arcClassRu": "Боевой дрон",
        "desc": "Средний дрон с 2 бронированными передними роторами. Патрулирует с Осами или охраняет крупных ARC.",
        "enDesc": "A medium drone with 2 armored front rotors, patrolling with Wasps or guarding larger ground ARCs.",
        "classHint": "C_LightDrone_Elite",
    },
    "Pop": {
        "ru": "Поп",
        "category": "Малые наземные",
        "arcClass": "Ball",
        "arcClassRu": "Шар",
        "desc": "Малый небронированный катящийся ARC. Взрывается при приближении.",
        "enDesc": "A small unarmored rolling ARC. Detonates when approached.",
        "classHint": "C_RollBot_Pop",
    },
    "Firefly": {
        "ru": "Светлячок",
        "category": "Малые летающие",
        "arcClass": "Combat Drone",
        "arcClassRu": "Боевой дрон",
        "desc": "Тяжелобронированный дрон с огнемётом на подвесе для ближней огневой поддержки.",
        "enDesc": "Heavily armored drone equipped with a gimbal-mounted flamethrower.",
        "classHint": "C_EliteDrone_Flamethrower",
    },
    "Rocketeer": {
        "ru": "Ракетчик",
        "category": "Крупные летающие",
        "arcClass": "Combat Drone",
        "arcClassRu": "Боевой дрон",
        "desc": "Грозный летающий ARC с мощными ракетными атаками и уроном по площади.",
        "enDesc": "A formidable flying ARC unit equipped with powerful rocket attacks and area-of-effect damage.",
        "classHint": "C_HeavyDrone_Missile",
    },
    "Snitch": {
        "ru": "Стукач",
        "category": "Малые летающие",
        "arcClass": "Reconnaissance Drone",
        "arcClassRu": "Разведывательный дрон",
        "desc": "Безоружный трёхроторный дрон-разведчик. При обнаружении вызывает подкрепление (обычно 2 Осы и 1 Шершень).",
        "enDesc": "A small unarmed 3-rotor drone that calls backup (usually 2 Wasps and 1 Hornet) when a Raider is detected.",
        "classHint": "C_SnitchBot_01",
    },
    "Turret": {
        "ru": "Турель",
        "category": "Малые наземные",
        "arcClass": "Turret",
        "arcClassRu": "Турель",
        "desc": "Малая небронированная поворотная турель, постоянно сканирующая движение; чаще всего крепится на стенах внутри зданий.",
        "enDesc": "A small unarmored rotating turret that scans for movement, usually mounted on indoor walls.",
        "classHint": "C_Turret",
    },
    "Sentinel": {
        "ru": "Часовой",
        "category": "Малые наземные",
        "arcClass": "Turret",
        "arcClassRu": "Турель",
        "desc": "Небронированная снайперская турель на крышах и уступах с уязвимой капсулой на поворотном рычаге.",
        "enDesc": "An unarmored sniper turret perched on buildings and ledges, with a small vulnerable capsule on its swiveling arm.",
        "classHint": "C_Sniper",
    },
    "Fireball": {
        "ru": "Огненный шар",
        "category": "Малые наземные",
        "arcClass": "Ball",
        "arcClassRu": "Шар",
        "desc": "Малый бронированный катящийся ARC, стреляющий огнём.",
        "enDesc": "A small armored rolling ARC that shoots fire.",
        "classHint": "C_RollBot_Flamethrower",
    },
    "Tick": {
        "ru": "Клещ",
        "category": "Малые наземные",
        "arcClass": "Hexapod",
        "arcClassRu": "Гексапод",
        "desc": "Малый небронированный ARC, прячется на стенах и потолках зданий; прыгает на рейдеров и цепляется к ним.",
        "enDesc": "A small unarmored ARC that hides on walls or ceilings inside buildings, leaping to latch onto Raiders.",
        "classHint": "C_TickBot",
    },
    "Comet": {
        "ru": "Комета",
        "category": "Малые наземные",
        "arcClass": "Ball",
        "arcClassRu": "Шар",
        "desc": "ARC, который таранит рейдеров и самоуничтожается с широким радиусом поражения.",
        "enDesc": "ARC machine that charges Raiders and self-destructs for wide-area damage.",
        "classHint": "C_Rollbot_Boom",
    },
    "Surveyor": {
        "ru": "Геодезист",
        "category": "Малые наземные",
        "arcClass": "Ball",
        "arcClassRu": "Шар",
        "desc": "Крупнейший из катящихся ARC; периодически останавливается для передачи сигналов и обычно убегает от рейдеров.",
        "enDesc": "The largest rolling ARC. Stops periodically to transmit signals and usually runs away from Raiders.",
        "classHint": "C_RollBot_01_Blockout_Normal",
    },
    "Shredder": {
        "ru": "Шреддер",
        "category": "Малые наземные",
        "arcClass": "Hover Drone",
        "arcClassRu": "Парящий дрон",
        "desc": "Опасный ARC из Стелла Монтис, проверяющий реакцию рейдеров в ближнем бою.",
        "enDesc": "First encountered in Stella Montis, challenging Raiders to stay sharp in close-quarter encounters.",
        "classHint": "C_Shredder",
    },
    "Spotter": {
        "ru": "Наводчик",
        "category": "Малые летающие",
        "arcClass": "Reconnaissance Drone",
        "arcClassRu": "Разведывательный дрон",
        "desc": "Безоружный ARC, подсвечивающий рейдеров лазером для точного наведения Бомбардира.",
        "enDesc": "Unarmed ARC that laser-marks Raiders in line of sight so the Bombardier can target them accurately.",
        "classHint": "C_Spotter",
    },
    "Skulker": {
        "ru": "Сталкер",
        "category": "Малые наземные",
        "arcClass": "Hover Drone",
        "arcClassRu": "Парящий дрон",
        "desc": "Малый парящий ARC с хвостовой турелью под тяжёлые боеприпасы.",
        "enDesc": "Small hovering ARC that attacks with a tail-mounted turret using heavy ammo.",
        "classHint": "C_Skulker",
    },
    "Leaper": {
        "ru": "Прыгун",
        "category": "Крупные наземные",
        "arcClass": "Quadruped",
        "arcClassRu": "Квадрупед",
        "desc": "Крупный тяжелобронированный паукообразный ARC с огромным прыжком и мощной ударной волной.",
        "enDesc": "A large heavily armored spider-like ARC capable of extreme jumps and a heavy-damage shockwave.",
        "classHint": "C_Meerkat",
    },
    "Bastion": {
        "ru": "Бастион",
        "category": "Крупные наземные",
        "arcClass": "Hexapod",
        "arcClassRu": "Гексапод",
        "desc": "Массивный тяжелобронированный ARC с автоматическим миниганом, обычно с воздушным прикрытием.",
        "enDesc": "A hulking heavily armored ARC housing a fully automatic minigun, normally backed by air support.",
        "classHint": "C_BullCrab_01",
    },
    "Bombardier": {
        "ru": "Бомбардир",
        "category": "Крупные наземные",
        "arcClass": "Hexapod",
        "arcClassRu": "Гексапод",
        "desc": "Крупный небронированный ARC с миномётом; всегда сопровождается 2 Наводчиками.",
        "enDesc": "A large unarmored ARC that launches mortars at exposed Raiders, always accompanied by 2 Spotters.",
        "classHint": "C_ChonkPlatform_Mortar",
    },
    "Queen": {
        "ru": "Королева",
        "category": "Гигантские",
        "arcClass": "Hexapod",
        "arcClassRu": "Гексапод",
        "desc": "Гигантский смертоносный ARC с артиллерийскими установками и лучом; охраняет Харвестер.",
        "enDesc": "A very large, lethal ARC armed with artillery pods and a devastating beam; guards the Harvester.",
        "classHint": "C_Chonk",
    },
    "Bully": {
        "ru": "Задира",
        "category": "Крупные наземные",
        "arcClass": "Quadruped",
        "arcClassRu": "Квадрупед",
        "desc": "Крупный маневренный ARC с дробовиком и кассетным гранатомётом на голове.",
        "enDesc": "Large, agile dog-like ARC armed with a shotgun and head-mounted cluster bomb launcher.",
        "classHint": "C_Tarragon_01",
    },
    "Matriarch": {
        "ru": "Матриарх",
        "category": "Гигантские",
        "arcClass": "Hexapod",
        "arcClassRu": "Гексапод",
        "desc": "Внушительный ARC, на фоне которого Королева кажется дружелюбной; появляется при особом условии карты.",
        "enDesc": "An imposing ARC machine that makes the Queen look friendly; found during a specific map condition.",
        "classHint": "C_Matriarch",
    },
}

_OFFICIAL_ARC_ORDER = list(_ARC_META.keys())


@dataclass
class ArcEntry:
    name: str
    ru_name: str
    category: str
    description: str
    en_description: str = ""
    arc_class: str = ""
    arc_class_ru: str = ""
    class_path: str = ""
    spawn_cost: Optional[int] = None
    in_server_enum: bool = True


def _load_arc_names_from_source() -> Tuple[List[str], str]:
    """Read exact Arcs.All list from Arcs.cs when available; fall back to embedded official list."""
    list_re = re.compile(r"public\s+static\s+IReadOnlyList<ArcClass>\s+All\s*\{[^}]*\}\s*=\s*\[([^\]]+)\]", re.S)
    for cand in ARCS_CS_CANDIDATES:
        try:
            if not cand.is_file():
                continue
            text = cand.read_text(encoding="utf-8-sig")
            m = list_re.search(text)
            if not m:
                continue
            names = [part.strip() for part in m.group(1).split(",") if part.strip()]
            if names and all(_SAFE_ARC_NAME_RE.match(n) for n in names) and len(names) >= len(_OFFICIAL_ARC_ORDER):
                return names, str(cand)
        except OSError:
            continue
    return list(_OFFICIAL_ARC_ORDER), "embedded Arcs.All"


def _load_spawn_costs(gd_dir: Path) -> Tuple[Dict[str, Tuple[str, int]], str]:
    costs_file = gd_dir / "arc-spawn-costs.json"
    by_class_short: Dict[str, Tuple[str, int]] = {}
    if not costs_file.is_file():
        return by_class_short, "unavailable"
    try:
        raw = json.loads(costs_file.read_text(encoding="utf-8-sig"))
        if isinstance(raw, list):
            for row in raw:
                if not isinstance(row, dict):
                    continue
                cls = str(row.get("arcClass") or "").strip()
                cost = row.get("cost")
                if not cls or not isinstance(cost, (int, float)):
                    continue
                short = cls.rsplit(".", 1)[-1]
                if short.endswith("_C"):
                    short = short[:-2]
                by_class_short[short.lower()] = (cls, int(cost))
        return by_class_short, str(costs_file)
    except (OSError, ValueError, TypeError):
        return {}, "unavailable"


def load_arc_catalog(gd_dir: Path = GAMEDATA_DIR) -> Tuple[List[ArcEntry], Dict[str, int], Dict[str, str]]:
    arc_names, enum_source = _load_arc_names_from_source()
    costs_by_short, costs_source = _load_spawn_costs(gd_dir)

    entries: List[ArcEntry] = []
    counts: Dict[str, int] = {cat: 0 for cat in CATEGORIES}
    for name in arc_names:
        meta = _ARC_META.get(name, {})
        ru = meta.get("ru") or name
        cat = meta.get("category") or "Малые наземные"
        desc = meta.get("desc") or ""
        en_desc = meta.get("enDesc") or desc
        arc_cls = meta.get("arcClass") or ""
        arc_cls_ru = meta.get("arcClassRu") or arc_cls
        hint = (meta.get("classHint") or "").lower()
        class_path = ""
        spawn_cost: Optional[int] = None
        if hint and hint in costs_by_short:
            class_path, spawn_cost = costs_by_short[hint]
        entries.append(ArcEntry(
            name=name,
            ru_name=ru,
            category=cat,
            description=desc,
            en_description=en_desc,
            arc_class=arc_cls,
            arc_class_ru=arc_cls_ru,
            class_path=class_path,
            spawn_cost=spawn_cost,
            in_server_enum=True,
        ))
        counts["Все"] += 1
        counts[cat] = counts.get(cat, 0) + 1

    meta_info = {
        "enumSource": enum_source,
        "costsSource": costs_source,
        "gamedataDir": str(gd_dir),
    }
    return entries, counts, meta_info


def read_host_config(conf_path: Path = HOST_CONF_FILE) -> Tuple[int, Path]:
    """Read admin-port and session-control-token-file strictly read-only from ares-host.conf."""
    admin_port = DEFAULT_ADMIN_PORT
    token_file = DEFAULT_TOKEN_FILE
    try:
        if not conf_path.is_file():
            return admin_port, token_file
        raw = conf_path.read_text(encoding="utf-8-sig")
        for line in raw.splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            key = k.strip().lower()
            val = v.strip().strip('"').strip("'")
            if key == "admin-port":
                try:
                    admin_port = int(val)
                except ValueError:
                    pass
            elif key == "session-control-token-file" and val:
                token_file = Path(val)
    except OSError:
        pass
    return admin_port, token_file


def normalize_remote_url(raw: str, default_port: int = DEFAULT_ADMIN_PORT) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    if "://" not in s:
        s = f"http://{s}"
    parsed = urllib.parse.urlsplit(s)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        scheme = "http"
    host = parsed.hostname or ""
    if not host:
        return ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = parsed.port if parsed.port is not None else default_port
    return f"{scheme}://{host}:{port}"


def _parse_host_port(base_url: str, fallback_port: int = DEFAULT_ADMIN_PORT) -> Tuple[str, int]:
    parsed = urllib.parse.urlsplit(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port if parsed.port is not None else (443 if parsed.scheme == "https" else fallback_port)
    return host, port


def clamp_qty(value: Any) -> int:
    try:
        q = int(value)
    except (ValueError, TypeError):
        q = 1
    return max(1, min(MAX_SPAWN_QTY, q))


def clamp_distance(value: Any) -> float:
    try:
        d = float(str(value).replace(",", "."))
    except (ValueError, TypeError):
        d = DEFAULT_DISTANCE_M
    return round(max(MIN_DISTANCE_M, min(MAX_DISTANCE_M, d)), 1)


def build_spawn_arguments(
    raid_id: str,
    arc_name: str,
    player: str,
    distance_m: Optional[float] = None,
    send_distance_arg: bool = True,
) -> List[str]:
    args = [raid_id, "spawn-arc", arc_name, player]
    if send_distance_arg and distance_m is not None:
        d = clamp_distance(distance_m)
        args.append(f"{d:g}")
    return args


def format_command_preview(
    raid_id: str,
    arc_name: str,
    player: str,
    qty: int = 1,
    distance_m: float = DEFAULT_DISTANCE_M,
    send_distance_arg: bool = True,
) -> str:
    rid = (raid_id or "<raid-id>").strip() or "<raid-id>"
    arc = (arc_name or "<arc>").strip() or "<arc>"
    pl = (player or "<player>").strip() or "<player>"
    q = clamp_qty(qty)
    args = build_spawn_arguments(rid, arc, pl, distance_m, send_distance_arg=send_distance_arg)
    one = "raid " + " ".join(args)
    return one if q == 1 else f"{one}  (×{q})"


def parse_raid_list_lines(lines: List[str]) -> List[Dict[str, Any]]:
    raids: List[Dict[str, Any]] = []
    for raw in lines:
        s = raw.strip()
        if not s or s.lower().startswith("no raid") or s.lower().startswith("no raids"):
            continue
        m = _RAID_LIST_RE.match(s)
        if not m:
            continue
        rid = m.group("id")
        raw_players = (m.group("players") or "").strip()
        players: List[str] = []
        if raw_players and raw_players != "-":
            players = [p.strip() for p in raw_players.split(",") if p.strip()]
        raids.append({
            "id": rid,
            "slot": int(m.group("slot")),
            "scenario": m.group("scenario"),
            "condition": m.group("condition") or "",
            "players": players,
            "starting": rid == "(starting)",
        })
    return raids


def parse_raid_players_lines(lines: List[str]) -> List[Dict[str, Any]]:
    players: List[Dict[str, Any]] = []
    for raw in lines:
        s = raw.strip()
        m = _RAID_PLAYER_RE.match(s)
        if not m:
            continue
        name = m.group("name")
        uid = m.group("uid")
        players.append({
            "userId": uid,
            "name": "" if name == "-" else name,
            "label": f"{name} ({uid})" if name != "-" else uid,
            "phase": m.group("phase"),
            "position": m.group("pos"),
            "yaw": m.group("yaw"),
        })
    return players


class HostAdminClient:
    """HTTP client for ARES-Host's HostAdminApi (local loopback or remote VPN proxy/tunnel)."""

    def __init__(self, conf_path: Path = HOST_CONF_FILE, settings_path: Path = SETTINGS_FILE) -> None:
        self.conf_path = conf_path
        self.settings_path = settings_path
        self.admin_port, self.token_file = read_host_config(conf_path)
        self.mode: str = "local"
        self.remote_url: str = DEFAULT_REMOTE_URL
        self.remote_token: str = ""
        self.send_distance_arg: bool = True
        self._load_settings()

    def _load_settings(self) -> None:
        try:
            if not self.settings_path.is_file():
                return
            data = json.loads(self.settings_path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                return
            mode = str(data.get("mode") or "local").strip().lower()
            self.mode = "remote" if mode == "remote" else "local"
            norm_url = normalize_remote_url(str(data.get("remote_url") or ""))
            if norm_url:
                self.remote_url = norm_url
            self.remote_token = str(data.get("remote_token") or "").strip()
            self.send_distance_arg = bool(data.get("send_distance_arg", True))
        except (OSError, ValueError, TypeError):
            pass

    def _save_settings(self) -> None:
        payload = {
            "mode": self.mode,
            "remote_url": self.remote_url,
            "remote_token": self.remote_token,
            "send_distance_arg": self.send_distance_arg,
        }
        try:
            self.settings_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _read_local_token(self) -> Optional[str]:
        try:
            if not self.token_file.is_file():
                return None
            tok = self.token_file.read_text(encoding="utf-8-sig").strip()
            return tok if len(tok) >= 32 else None
        except OSError:
            return None

    def get_settings(self) -> Dict[str, Any]:
        self.admin_port, self.token_file = read_host_config(self.conf_path)
        base_url = self._active_base_url()
        host, port = _parse_host_port(base_url, self.admin_port)
        has_remote_tok = len(self.remote_token) >= 32
        has_local_tok = self._read_local_token() is not None
        return {
            "connectionMode": self.mode,
            "remoteUrl": self.remote_url,
            "hasRemoteToken": has_remote_tok,
            "hasLocalToken": has_local_tok,
            "usingSharedLocalToken": (self.mode == "remote" and not has_remote_tok and has_local_tok),
            "sendDistanceArg": self.send_distance_arg,
            "localPort": self.admin_port,
            "localTokenFile": str(self.token_file),
            "activeHost": host,
            "activePort": port,
            "endpoint": f"{base_url}/admin/command",
        }

    def update_settings(
        self,
        mode: str,
        remote_url: Optional[str] = None,
        remote_token: Optional[str] = None,
        clear_token: bool = False,
        send_distance_arg: Optional[bool] = None,
    ) -> Tuple[bool, str]:
        m = (mode or "local").strip().lower()
        if m not in ("local", "remote"):
            return False, "Режим должен быть 'local' или 'remote'."
        if remote_url is not None:
            raw_url = remote_url.strip()
            if raw_url:
                norm = normalize_remote_url(raw_url)
                if not norm:
                    return False, "Некорректный адрес удалённого сервера (пример: http://127.0.0.1:18082)."
                self.remote_url = norm
        if clear_token:
            self.remote_token = ""
        elif remote_token is not None:
            tok = remote_token.strip()
            if tok:
                if len(tok) < 32:
                    return False, "Токен оператора должен быть не короче 32 символов."
                self.remote_token = tok
        if send_distance_arg is not None:
            self.send_distance_arg = bool(send_distance_arg)
        self.mode = m
        self._save_settings()
        return True, "Настройки подключения сохранены."

    def _active_base_url(self) -> str:
        if self.mode == "remote":
            norm = normalize_remote_url(self.remote_url)
            if norm:
                return norm
        return f"http://127.0.0.1:{self.admin_port}"

    def _read_token(self) -> Optional[str]:
        if self.mode == "remote" and len(self.remote_token) >= 32:
            return self.remote_token
        return self._read_local_token()

    def _tcp_open(self, timeout: Optional[float] = None) -> bool:
        base_url = self._active_base_url()
        host, port = _parse_host_port(base_url, self.admin_port)
        if port <= 0:
            return False
        to = timeout if timeout is not None else (1.0 if self.mode == "remote" else 0.35)
        try:
            with socket.create_connection((host, port), timeout=to):
                return True
        except OSError:
            return False

    def run_command(self, name: str, arguments: List[str], timeout: float = 5.0) -> Dict[str, Any]:
        self.admin_port, self.token_file = read_host_config(self.conf_path)
        base_url = self._active_base_url()
        host, port = _parse_host_port(base_url, self.admin_port)
        if port <= 0:
            return {
                "ok": False,
                "status_code": 0,
                "lines": [],
                "error": "admin_disabled",
                "message": "Admin API отключен в ares-host.conf (admin-port = 0).",
            }
        token = self._read_token()
        if not token:
            msg = (
                "Укажите токен оператора (минимум 32 символа) для удалённого сервера."
                if self.mode == "remote"
                else f"Токен оператора не найден: {self.token_file}"
            )
            return {
                "ok": False,
                "status_code": 0,
                "lines": [],
                "error": "token_missing",
                "message": msg,
            }
        tcp_timeout = 1.0 if self.mode == "remote" else 0.25
        if not self._tcp_open(timeout=tcp_timeout):
            hint = (
                "Проверьте Radmin VPN / сеть и доступность порта 18082."
                if self.mode == "remote"
                else "Запустите start_server.bat."
            )
            return {
                "ok": False,
                "status_code": 0,
                "lines": [],
                "error": "host_offline",
                "message": f"ARES-Host офлайн ({host}:{port}). {hint}",
            }

        url = f"{base_url}/admin/command"
        payload = json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Content-Length": str(len(payload)),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = resp.status
                body = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            raw_err = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            try:
                body = json.loads(raw_err)
            except Exception:
                body = {"lines": [raw_err or str(exc)], "error": f"http_{exc.code}"}
            lines = [str(x) for x in (body.get("lines") or [])]
            return {
                "ok": False,
                "status_code": exc.code,
                "lines": lines,
                "error": body.get("error") or f"http_{exc.code}",
                "message": lines[0] if lines else (
                    "Неверный токен оператора (HTTP 401/403)." if exc.code in (401, 403) else f"HTTP {exc.code}"
                ),
            }
        except (urllib.error.URLError, TimeoutError, OSError):
            hint = (
                "Проверьте Radmin VPN / сеть и доступность порта 18082."
                if self.mode == "remote"
                else "Запустите start_server.bat."
            )
            return {
                "ok": False,
                "status_code": 0,
                "lines": [],
                "error": "host_offline",
                "message": f"ARES-Host не отвечает на {host}:{port}. {hint}",
            }

        lines = [str(x) for x in (body.get("lines") or [])]
        err = body.get("error")
        msg = " | ".join(lines) if lines else ("OK" if not err else str(err))
        return {
            "ok": code == 200 and not err,
            "status_code": code,
            "lines": lines,
            "error": err,
            "message": msg,
        }

    def list_accounts(self) -> Tuple[List[str], str, bool]:
        accounts = list(DEFAULT_ACCOUNTS)
        seen = {a.lower() for a in accounts}
        if not self._tcp_open():
            return accounts, "defaults", False
        res = self.run_command("account", ["list"], timeout=2.0)
        if not res["ok"]:
            return accounts, "defaults", False
        for line in res["lines"]:
            parts = line.strip().split()
            if not parts:
                continue
            name = parts[0]
            if name.lower().endswith("account(s).") or name.isdigit():
                continue
            if len(parts) >= 3 and parts[1].lower() == "id" and _SAFE_ACCOUNT_RE.match(name):
                if name.lower() not in seen:
                    accounts.append(name)
                    seen.add(name.lower())
        return accounts, ("remote-admin" if self.mode == "remote" else "host-admin"), True

    def list_raids(self) -> Dict[str, Any]:
        if not self._tcp_open():
            return {"online": False, "raids": [], "players": [], "message": "ARES-Host офлайн"}
        res = self.run_command("raid", ["list"], timeout=3.0)
        if not res["ok"]:
            return {"online": False, "raids": [], "players": [], "message": res["message"]}
        raids = parse_raid_list_lines(res["lines"])
        # Fetch detailed player positions/yaw for each running raid
        all_players: List[Dict[str, Any]] = []
        for raid in raids:
            if raid["starting"] or not _SAFE_RAID_ID_RE.match(raid["id"]):
                raid["playerDetails"] = []
                continue
            pres = self.run_command("raid", [raid["id"], "players"], timeout=3.0)
            details = parse_raid_players_lines(pres["lines"]) if pres["ok"] else []
            raid["playerDetails"] = details
            for p in details:
                all_players.append({**p, "raidId": raid["id"], "scenario": raid["scenario"]})
        msg = (
            f"Активных рейдов: {len(raids)}"
            if raids
            else "Сейчас нет активных рейдов"
        )
        return {"online": True, "raids": raids, "players": all_players, "message": msg}

    def check_status(self) -> Dict[str, Any]:
        self.admin_port, self.token_file = read_host_config(self.conf_path)
        base_url = self._active_base_url()
        host, port = _parse_host_port(base_url, self.admin_port)
        token_ok = self._read_token() is not None
        online = False
        message = ""
        if port <= 0:
            message = "Admin API отключен (admin-port = 0)"
        elif not token_ok:
            message = (
                "Не задан токен для удалённого сервера"
                if self.mode == "remote"
                else f"Токен не найден: {self.token_file.name}"
            )
        elif not self._tcp_open():
            message = f"ARES-Host офлайн ({host}:{port})"
        else:
            probe = self.run_command("raid", ["list"], timeout=2.0)
            if probe["ok"]:
                online = True
                kind = "удалённому" if self.mode == "remote" else "локальному"
                raids = parse_raid_list_lines(probe["lines"])
                message = f"Подключено к {kind} ARES-Host ({host}:{port}) · рейдов: {len(raids)}"
            else:
                message = probe["message"]
        return {
            "online": online,
            "mode": "host_admin_http",
            "connection_mode": self.mode,
            "remote_url": self.remote_url,
            "has_remote_token": len(self.remote_token) >= 32,
            "send_distance_arg": self.send_distance_arg,
            "admin_port": port,
            "active_host": host,
            "endpoint": f"{base_url}/admin/command",
            "token_configured": token_ok,
            "token_file": str(self.token_file) if self.mode == "local" else "(remote token)",
            "message": message,
        }


class ClientLifecycle:
    """Tracks browser window heartbeat and shuts down cleanly when the window closes (F5-safe)."""

    def __init__(
        self,
        auto_close: bool = True,
        shutdown_grace: float = 2.5,
        startup_grace: float = 60.0,
        heartbeat_timeout: float = 90.0,
    ) -> None:
        self.auto_close = auto_close
        self.shutdown_grace = shutdown_grace
        self.startup_grace = startup_grace
        self.heartbeat_timeout = heartbeat_timeout
        self._lock = threading.Lock()
        self._started_at = time.monotonic()
        self._last_alive = self._started_at
        self._seen_client = False
        self._shutdown_requested_at: Optional[float] = None
        self._stopping = False
        self._server: Optional[ThreadingHTTPServer] = None

    def attach_server(self, srv: ThreadingHTTPServer) -> None:
        with self._lock:
            self._server = srv

    def mark_alive(self) -> None:
        now = time.monotonic()
        with self._lock:
            self._seen_client = True
            self._last_alive = now
            self._shutdown_requested_at = None

    def request_shutdown(self) -> None:
        if not self.auto_close:
            return
        with self._lock:
            if self._shutdown_requested_at is None:
                self._shutdown_requested_at = time.monotonic()

    def should_exit(self, now: Optional[float] = None) -> bool:
        if not self.auto_close:
            return False
        t = time.monotonic() if now is None else now
        with self._lock:
            if self._stopping:
                return True
            if self._shutdown_requested_at is not None and (t - self._shutdown_requested_at) >= self.shutdown_grace:
                return True
            if self._seen_client and (t - self._last_alive) >= self.heartbeat_timeout:
                return True
            if not self._seen_client and (t - self._started_at) >= self.startup_grace:
                return True
            return False

    def trigger_stop(self) -> None:
        with self._lock:
            if self._stopping:
                return
            self._stopping = True
            srv = self._server
        if srv is not None:
            threading.Thread(target=srv.shutdown, daemon=True).start()

    def start_watcher(self, interval: float = 0.25) -> None:
        if not self.auto_close:
            return

        def _loop() -> None:
            while not self.should_exit():
                time.sleep(interval)
            self.trigger_stop()

        threading.Thread(target=_loop, daemon=True).start()


class AppState:
    def __init__(self, auto_close: bool = True) -> None:
        self.arcs, self.counts, self.catalog_meta = load_arc_catalog(GAMEDATA_DIR)
        self.arc_by_name: Dict[str, ArcEntry] = {a.name.lower(): a for a in self.arcs}
        self.host = HostAdminClient(HOST_CONF_FILE, SETTINGS_FILE)
        self.lifecycle = ClientLifecycle(auto_close=auto_close)
        self.log_lock = threading.Lock()
        self.spawn_log: List[Dict[str, Any]] = []
        self.catalog_payload = {
            "categories": CATEGORIES,
            "counts": self.counts,
            "total": len(self.arcs),
            "meta": self.catalog_meta,
            "maxQty": MAX_SPAWN_QTY,
            "minDistanceM": MIN_DISTANCE_M,
            "maxDistanceM": MAX_DISTANCE_M,
            "defaultDistanceM": DEFAULT_DISTANCE_M,
            "distanceGapNote": (
                "Дистанция в метрах (1–200) отправляется 3-м аргументом: "
                "spawn-arc <arc> <player> <distance-metres>. "
                "При пустом/отключённом 3-м аргументе сервер использует безопасную дистанцию по умолчанию."
            ),
            "arcs": [
                {
                    "name": a.name,
                    "ruName": a.ru_name,
                    "category": a.category,
                    "description": a.description,
                    "enDescription": a.en_description or a.description,
                    "arcClass": a.arc_class,
                    "arcClassRu": a.arc_class_ru,
                    "classPath": a.class_path,
                    "spawnCost": a.spawn_cost,
                    "icon": find_arc_icon(a.name),
                    "classIcon": find_arc_class_icon(a.name),
                }
                for a in self.arcs
            ],
        }

    def record_log(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        stamped = {"time": datetime.datetime.now().strftime("%H:%M:%S"), **entry}
        with self.log_lock:
            self.spawn_log.insert(0, stamped)
            del self.spawn_log[150:]
        return stamped


def _make_handler(state: AppState):
    class ArcSpawnerHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_bytes(self, code: int, body: bytes, content_type: str, cache: str = "no-store") -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            if cache.startswith("no-store"):
                self.send_header("Pragma", "no-cache")
                self.send_header("Expires", "0")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, code: int, obj: Any) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(code, body, "application/json; charset=utf-8")

        def _read_json_body(self) -> Optional[Dict[str, Any]]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return None
            if length < 0 or length > 262144:
                return None
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else None
            except Exception:
                return None

        def do_GET(self) -> None:
            path = urllib.parse.urlsplit(self.path).path

            if path in ("/", "/index.html"):
                state.lifecycle.mark_alive()
                if not UI_HTML_FILE.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"UI not found: {UI_HTML_FILE}"})
                    return
                self._send_bytes(HTTPStatus.OK, UI_HTML_FILE.read_bytes(), "text/html; charset=utf-8")
                return

            if path == "/api/catalog":
                state.lifecycle.mark_alive()
                self._send_json(HTTPStatus.OK, state.catalog_payload)
                return

            if path == "/api/heartbeat":
                state.lifecycle.mark_alive()
                self._send_json(HTTPStatus.OK, {"ok": True, "autoClose": state.lifecycle.auto_close})
                return

            if path == "/api/status":
                self._send_json(HTTPStatus.OK, state.host.check_status())
                return

            if path == "/api/connection":
                payload = state.host.get_settings()
                payload.update(state.host.check_status())
                self._send_json(HTTPStatus.OK, payload)
                return

            if path == "/api/accounts":
                accounts, source, online = state.host.list_accounts()
                self._send_json(HTTPStatus.OK, {"accounts": accounts, "source": source, "online": online})
                return

            if path == "/api/raids":
                self._send_json(HTTPStatus.OK, state.host.list_raids())
                return

            if path == "/api/log":
                with state.log_lock:
                    self._send_json(HTTPStatus.OK, {"log": list(state.spawn_log)})
                return

            if path.startswith("/icon/classes/"):
                fname = urllib.parse.unquote(path[len("/icon/classes/"):])
                if not _SAFE_ICON_NAME_RE.match(fname):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid class icon name"})
                    return
                cls_root = CLASSES_ICONS_DIR.resolve()
                target = (cls_root / fname).resolve()
                try:
                    target.relative_to(cls_root)
                except ValueError:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden"})
                    return
                if not target.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Class icon not found"})
                    return
                mime = _ICON_MIME.get(target.suffix.lower(), "application/octet-stream")
                self._send_bytes(HTTPStatus.OK, target.read_bytes(), mime, cache="public, max-age=86400")
                return

            if path.startswith("/icon/"):
                fname = urllib.parse.unquote(path[len("/icon/"):])
                if not _SAFE_ICON_NAME_RE.match(fname):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid icon name"})
                    return
                icons_root = ICONS_DIR.resolve()
                target = (icons_root / fname).resolve()
                try:
                    target.relative_to(icons_root)
                except ValueError:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden"})
                    return
                if not target.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Icon not found"})
                    return
                mime = _ICON_MIME.get(target.suffix.lower(), "application/octet-stream")
                self._send_bytes(HTTPStatus.OK, target.read_bytes(), mime, cache="public, max-age=86400")
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            path = urllib.parse.urlsplit(self.path).path

            if path == "/api/heartbeat":
                state.lifecycle.mark_alive()
                self._send_json(HTTPStatus.OK, {"ok": True, "autoClose": state.lifecycle.auto_close})
                return

            if path == "/api/shutdown":
                state.lifecycle.request_shutdown()
                self._send_json(HTTPStatus.OK, {"ok": True, "autoClose": state.lifecycle.auto_close})
                return

            if path == "/api/connection":
                body = self._read_json_body()
                if body is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid JSON body"})
                    return
                ok, msg = state.host.update_settings(
                    mode=str(body.get("mode") or "local"),
                    remote_url=str(body.get("remoteUrl")) if body.get("remoteUrl") is not None else None,
                    remote_token=str(body.get("remoteToken")) if body.get("remoteToken") is not None else None,
                    clear_token=bool(body.get("clearToken")),
                    send_distance_arg=body.get("sendDistanceArg") if "sendDistanceArg" in body else None,
                )
                if not ok:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": msg, "message": msg})
                    return
                st = state.host.check_status()
                raids_info = state.host.list_raids()
                accounts, source, online = state.host.list_accounts()
                payload = state.host.get_settings()
                payload.update(st)
                payload.update({
                    "ok": True,
                    "saveMessage": msg,
                    "accounts": accounts,
                    "accountsSource": source,
                    "accountsOnline": online,
                    "raids": raids_info.get("raids", []),
                })
                self._send_json(HTTPStatus.OK, payload)
                return

            if path == "/api/spawn":
                body = self._read_json_body()
                if body is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid JSON body"})
                    return
                arc_name_raw = str(body.get("arc") or "").strip()
                arc_entry = state.arc_by_name.get(arc_name_raw.lower())
                if arc_entry is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Неизвестный ARC: {arc_name_raw}"})
                    return
                player = str(body.get("player") or "").strip()
                if not _SAFE_ACCOUNT_RE.match(player):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Укажите корректного рейдера (имя аккаунта или ID)."})
                    return
                raid_id = str(body.get("raidId") or "").strip()
                qty = clamp_qty(body.get("qty", 1))
                distance_m = clamp_distance(body.get("distance", DEFAULT_DISTANCE_M))
                dry_run = bool(body.get("dryRun", False))
                send_dist = bool(body.get("sendDistanceArg", state.host.send_distance_arg))

                if not raid_id and not dry_run:
                    # Auto-pick active raid if exactly one is running
                    raids_info = state.host.list_raids()
                    running = [r for r in raids_info.get("raids", []) if not r.get("starting")]
                    if len(running) == 1:
                        raid_id = running[0]["id"]
                    elif not raids_info.get("online"):
                        self._send_json(HTTPStatus.OK, {
                            "ok": False,
                            "spawned": 0,
                            "failed": qty,
                            "command_sample": format_command_preview(raid_id, arc_entry.name, player, qty, distance_m, send_dist),
                            "message": raids_info.get("message") or "ARES-Host офлайн.",
                            "results": [],
                        })
                        return
                    else:
                        self._send_json(HTTPStatus.BAD_REQUEST, {
                            "ok": False,
                            "error": "Нет однозначного активного рейда — выберите рейд в списке." if running else "Нет активных рейдов. Запустите рейд и обновите список.",
                        })
                        return

                effective_raid_id = raid_id or "<raid-id>"
                if not dry_run and not _SAFE_RAID_ID_RE.match(effective_raid_id):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Некорректный ID рейда: {effective_raid_id}"})
                    return

                args = build_spawn_arguments(
                    effective_raid_id,
                    arc_entry.name,
                    player,
                    distance_m=distance_m,
                    send_distance_arg=send_dist,
                )
                cmd_preview = format_command_preview(
                    effective_raid_id, arc_entry.name, player, qty, distance_m, send_dist
                )

                if dry_run:
                    entry = state.record_log({
                        "arc": arc_entry.name,
                        "ruName": arc_entry.ru_name,
                        "player": player,
                        "raidId": effective_raid_id,
                        "qty": qty,
                        "distance": distance_m,
                        "sendDistanceArg": send_dist,
                        "ok": True,
                        "dryRun": True,
                        "command": cmd_preview,
                        "message": f"Тест (dry-run): команда сформирована ({cmd_preview})",
                    })
                    self._send_json(HTTPStatus.OK, {
                        "ok": True,
                        "dryRun": True,
                        "spawned": 0,
                        "failed": 0,
                        "command_sample": cmd_preview,
                        "arguments_sample": args,
                        "message": entry["message"],
                        "results": [entry],
                    })
                    return

                spawned = 0
                failed = 0
                results: List[Dict[str, Any]] = []
                for idx in range(1, qty + 1):
                    res = state.host.run_command("raid", args, timeout=6.0)
                    lines = res.get("lines") or []
                    really_ok = bool(res["ok"]) and (
                        any("Spawned ARC" in ln for ln in lines) or not res.get("error")
                    )
                    if really_ok:
                        spawned += 1
                    else:
                        failed += 1
                    msg = lines[0] if lines else res.get("message", "")
                    results.append({
                        "index": idx,
                        "ok": really_ok,
                        "status_code": res["status_code"],
                        "message": msg,
                        "lines": lines,
                        "command": "raid " + " ".join(args),
                    })
                    # Stop early if host is offline, token is wrong, or raid/player doesn't exist
                    if not really_ok and res.get("error") in (
                        "host_offline",
                        "token_missing",
                        "player_not_found",
                        "raid_not_found",
                        "invalid_admin_command",
                        "operator_authentication_required",
                    ):
                        failed += qty - idx
                        break

                summary_msg = (
                    f"Заспавнено: {spawned}/{qty} ({arc_entry.ru_name}) перед {player}"
                    if spawned > 0
                    else (results[0]["message"] if results else "Не удалось заспавнить ARC")
                )
                state.record_log({
                    "arc": arc_entry.name,
                    "ruName": arc_entry.ru_name,
                    "player": player,
                    "raidId": effective_raid_id,
                    "qty": qty,
                    "distance": distance_m,
                    "sendDistanceArg": send_dist,
                    "spawned": spawned,
                    "failed": failed,
                    "ok": spawned > 0 and failed == 0,
                    "command": cmd_preview,
                    "message": summary_msg,
                })
                self._send_json(HTTPStatus.OK, {
                    "ok": spawned > 0 and failed == 0,
                    "spawned": spawned,
                    "failed": failed,
                    "command_sample": cmd_preview,
                    "arguments_sample": args,
                    "message": summary_msg,
                    "results": results,
                })
                return

            if path == "/api/despawn-all":
                body = self._read_json_body()
                if body is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid JSON body"})
                    return
                raid_id = str(body.get("raidId") or "").strip()
                if not raid_id:
                    raids_info = state.host.list_raids()
                    running = [r for r in raids_info.get("raids", []) if not r.get("starting")]
                    if len(running) == 1:
                        raid_id = running[0]["id"]
                    else:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Выберите активный рейд."})
                        return
                if not _SAFE_RAID_ID_RE.match(raid_id):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Некорректный ID рейда: {raid_id}"})
                    return
                res = state.host.run_command("raid", [raid_id, "despawn-arcs"], timeout=6.0)
                msg = res["lines"][0] if res.get("lines") else res.get("message", "")
                state.record_log({
                    "arc": "ALL",
                    "ruName": "Очистка всех ARC",
                    "player": "-",
                    "raidId": raid_id,
                    "qty": 0,
                    "distance": 0,
                    "ok": bool(res["ok"]),
                    "command": f"raid {raid_id} despawn-arcs",
                    "message": msg,
                })
                self._send_json(HTTPStatus.OK, {"ok": bool(res["ok"]), "message": msg, "lines": res.get("lines", [])})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    return ArcSpawnerHandler


def _start_server(state: AppState, host: str = DEFAULT_BIND_HOST, port: int = DEFAULT_WEB_PORT) -> ThreadingHTTPServer:
    handler = _make_handler(state)
    try:
        return ThreadingHTTPServer((host, port), handler)
    except OSError:
        return ThreadingHTTPServer((host, 0), handler)


def _open_app_window(url: str) -> None:
    for exe in EDGE_CANDIDATES:
        if exe.is_file():
            try:
                subprocess.Popen(
                    [str(exe), f"--app={url}", "--window-size=1360,880"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                return
            except OSError:
                pass
    webbrowser.open(url)


def run_self_test() -> int:
    print("=== ARES ARC Spawner (Web UI) self-test ===")
    state = AppState(auto_close=False)
    errors = 0

    print(f"Enum source: {state.catalog_meta['enumSource']}")
    print(f"Costs source: {state.catalog_meta['costsSource']}")
    print(f"Host conf: {HOST_CONF_FILE} -> admin-port={state.host.admin_port}, token_file={state.host.token_file}")
    print(f"Total ARCs loaded: {len(state.arcs)}")
    for cat in CATEGORIES:
        print(f"  {cat}: {state.counts.get(cat, 0)}")
    with_cost = sum(1 for a in state.arcs if a.spawn_cost is not None)
    print(f"Matched with arc-spawn-costs.json: {with_cost}/{len(state.arcs)}")
    for a in state.arcs[:6]:
        print(f"  - {a.ru_name} ({a.name}) [{a.category}] cost={a.spawn_cost}")

    # Test parsers
    parsed_raids = parse_raid_list_lines([
        "0a1b2c3d-1111-2222-3333-444455556666  slot 0  TheDam (NightRaid)  players: raider, raider2"
    ])
    assert len(parsed_raids) == 1 and parsed_raids[0]["players"] == ["raider", "raider2"]
    parsed_players = parse_raid_players_lines([
        "101 raider Possessed at (1200, -500, 150) yaw 90"
    ])
    assert len(parsed_players) == 1 and parsed_players[0]["name"] == "raider"
    print("Parsers OK (raid list + raid players)")

    # Smoke-test HTTP server on ephemeral loopback port
    srv = _start_server(state, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(f"{base}/", timeout=3) as r:
            html = r.read().decode("utf-8")
            assert r.status == 200 and "ARES ARC Spawner" in html
            print(f"HTTP GET / -> 200 OK ({len(html)} chars)")

        with urllib.request.urlopen(f"{base}/api/catalog", timeout=3) as r:
            cat = json.loads(r.read().decode("utf-8"))
            assert r.status == 200 and cat["total"] == len(state.arcs)
            print(f"HTTP GET /api/catalog -> 200 OK (total={cat['total']})")

        with urllib.request.urlopen(f"{base}/api/status", timeout=3) as r:
            st = json.loads(r.read().decode("utf-8"))
            assert r.status == 200 and "online" in st and "has_remote_token" in st
            print(f"HTTP GET /api/status -> 200 OK (online={st['online']}, mode={st['connection_mode']}, port={st['admin_port']})")

        with urllib.request.urlopen(f"{base}/api/connection", timeout=3) as r:
            conn = json.loads(r.read().decode("utf-8"))
            assert r.status == 200 and "remote_token" not in conn and "remoteToken" not in conn
            print("HTTP GET /api/connection -> 200 OK (token NOT leaked)")

        # Dry-run spawn (live format: 2 args)
        payload = json.dumps({
            "arc": "Wasp",
            "player": "raider2",
            "raidId": "0a1b2c3d",
            "qty": 3,
            "distance": 12.5,
            "dryRun": True,
            "sendDistanceArg": False,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/api/spawn",
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json", "Content-Length": str(len(payload))},
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            dr = json.loads(r.read().decode("utf-8"))
            assert r.status == 200 and dr["ok"] and dr["arguments_sample"] == ["0a1b2c3d", "spawn-arc", "Wasp", "raider2"]
            print(f"HTTP POST /api/spawn (dry-run live) -> 200 OK | {dr['command_sample']}")

        # Dry-run spawn (experimental distance arg)
        payload2 = json.dumps({
            "arc": "Bastion",
            "player": "raider",
            "raidId": "0a1b2c3d",
            "qty": 1,
            "distance": 15,
            "dryRun": True,
            "sendDistanceArg": True,
        }).encode("utf-8")
        req2 = urllib.request.Request(
            f"{base}/api/spawn",
            data=payload2,
            method="POST",
            headers={"Content-Type": "application/json", "Content-Length": str(len(payload2))},
        )
        with urllib.request.urlopen(req2, timeout=3) as r:
            dr2 = json.loads(r.read().decode("utf-8"))
            assert r.status == 200 and dr2["ok"] and dr2["arguments_sample"] == ["0a1b2c3d", "spawn-arc", "Bastion", "raider", "15"]
            print(f"HTTP POST /api/spawn (dry-run +dist) -> 200 OK | {dr2['command_sample']}")
    except Exception as exc:
        print(f"  [ERROR] Smoke test failed: {exc}")
        errors += 1
    finally:
        srv.shutdown()
        srv.server_close()

    print(f"\nSelf-test complete. Errors: {errors}")
    return 1 if errors else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return run_self_test()

    bind_host = DEFAULT_BIND_HOST
    if "--host" in sys.argv:
        idx = sys.argv.index("--host")
        if idx + 1 < len(sys.argv):
            cand = sys.argv[idx + 1].strip()
            if cand:
                bind_host = cand

    port = DEFAULT_WEB_PORT
    if "--port" in sys.argv:
        idx = sys.argv.index("--port")
        if idx + 1 < len(sys.argv):
            try:
                port = int(sys.argv[idx + 1])
            except ValueError:
                pass

    no_browser = "--no-browser" in sys.argv
    no_auto_close = "--no-auto-close" in sys.argv
    state = AppState(auto_close=not no_auto_close)
    srv = _start_server(state, host=bind_host, port=port)
    state.lifecycle.attach_server(srv)
    state.lifecycle.start_watcher()
    actual_port = srv.server_address[1]
    display_host = "127.0.0.1" if bind_host in ("0.0.0.0", "::") else bind_host
    url = f"http://{display_host}:{actual_port}/"

    if not no_browser:
        threading.Timer(0.25, _open_app_window, args=(url,)).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
