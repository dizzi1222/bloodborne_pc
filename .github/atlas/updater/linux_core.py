# SPDX-License-Identifier: GPL-2.0-or-later
"""Hunter's Atlas updater core for Linux: the same interface as core.py (resolve_root,
Updater.plan/run/restore, Plan) for the Linux edition.

The Linux edition is one AppImage (SuperMedo's Linux beta with the native-mod host) with its own
data folder, ~/.local/share/bbport-atlas, apart from the official build's ~/.local/share/bbport.
The mod is the published Hunter's Atlas maps and art (the 0.1.2 mod package, unchanged since)
with the native-modules package over it: both modules (hunters_atlas.dll, hunters_atlas.so) and
the manifest naming them. Every download is checked against GitHub's SHA-256 of the asset.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import ssl


def _use_system_certificates() -> None:
    """The one-file program carries the OpenSSL of the distribution it was built on (Ubuntu), which
    looks for certificate authorities in that distribution's place. Elsewhere (Fedora, Bazzite,
    SteamOS, Arch) point it at this system's bundle, before any HTTPS request."""
    if os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"):
        return
    default = ssl.get_default_verify_paths()
    if (default.cafile and os.path.isfile(default.cafile)) or \
            (default.capath and os.path.isdir(default.capath) and any(os.scandir(default.capath))):
        return
    for bundle in ("/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/certs/ca-certificates.crt",
                   "/etc/ssl/ca-bundle.pem", "/etc/ssl/cert.pem",
                   "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem"):
        if os.path.isfile(bundle):
            os.environ["SSL_CERT_FILE"] = bundle
            return


_use_system_certificates()

from core import (UpdaterError, RootNotFound, download, ensure_free_space, http_json,  # noqa: F401
                  sha256_file, vcmp, vtuple)
from i18n import tr

FORK_REPO = "dizzi1222/bloodborne_pc"
UPSTREAM_REPO = "Supermedo/bloodborne_pc"
# The SuperMedo Linux release of editions published without atlas-linux.json (the first one).
# Later editions name their base in that asset: CI builds each new SuperMedo Linux release.
BASE_RELEASE = "linux-seamless-beta.1"
LINUX_APPIMAGE = "Bloodborne-Linux-x86_64.AppImage"
RELEASE_PREFIX = "hunters-atlas-linux-v"
APPIMAGE_ASSET = "Bloodborne-HuntersAtlas-Linux-x86_64.AppImage"
MODULES_RE = re.compile(r"^Hunters-Atlas-(\d+(?:\.\d+)*)-native-modules\.zip$")
# Maps, art and baked tiles: identical in 0.1.2 and 0.1.3 (only the modules and manifest changed).
DATA_TAG = "hunters-atlas-v0.1.2"
DATA_ASSET = "Hunters-Atlas-0.1.2-bbport-mod.zip"
MOD_FOLDER = "Hunter's Atlas"
STATE_FILE = "atlas-linux.json"
APP_NAME = "Bloodborne-HuntersAtlas.AppImage"
UPDATER_NAME = "HuntersAtlasUpdater"
DESKTOP_GAME = "bloodborne-hunters-atlas.desktop"
DESKTOP_UPDATER = "bloodborne-hunters-atlas-updater.desktop"
# Carried over from the official build's data folder on the first installation.
FIRST_COPY = ("user", "bbport.ini", "input.ini", "patches.json")


def xdg_data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def default_root() -> Path:
    return xdg_data_home() / "bbport-atlas"


def official_data_dir() -> Path:
    return xdg_data_home() / "bbport"


def resolve_root(explicit: str | Path | None = None) -> Path:
    """The edition's data folder. It need not exist yet: the first update creates it."""
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if root.exists() and not root.is_dir():
            raise RootNotFound(tr(f"No es una carpeta: {root}", f"Not a folder: {root}"))
        return root
    env = os.environ.get("BB_ATLAS_DATA_DIR")
    return Path(env).expanduser().resolve() if env else default_root()


def running_games() -> list[str]:
    """Running bbport game processes (bb-probe): files cannot be replaced under them."""
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv0 = (entry / "cmdline").read_bytes().split(b"\0", 1)[0].decode(errors="replace")
        except OSError:
            continue
        if Path(argv0).name in ("bb-probe", "bb-play"):
            found.append(f"{Path(argv0).name} ({entry.name})")
    return found


@dataclass
class Asset:
    name: str
    url: str
    sha256: str
    size: int


@dataclass
class LinuxRelease:
    tag: str
    version: str
    vtuple: tuple[int, ...]
    prerelease: bool
    appimage: Asset
    modules: Asset
    mod_version: str
    html_url: str
    info_url: str = ""
    base: str = BASE_RELEASE

    @property
    def host_version(self) -> str:  # gui.py's name for what is installed
        return self.version


@dataclass
class UpstreamInfo:
    version: str


@dataclass
class ModInfo:
    mod_version: str


@dataclass
class LocalState:
    root: Path
    version: str
    base_version: str
    atlas_rev: int
    host_intact: bool
    mod_installed: bool
    mod_dir: Path
    appimage: Path
    state: dict = field(default_factory=dict)


@dataclass
class Plan:
    local: LocalState
    latest_upstream: UpstreamInfo | None
    best_host: LinuxRelease | None
    matching_upstream: UpstreamInfo | None
    latest_mod: ModInfo | None
    needs_official: bool = False
    needs_host: bool = False
    needs_mod: bool = False
    needs_data: bool = False
    up_to_date: bool = False
    warning: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def target_version(self) -> str:
        return self.best_host.version if self.best_host else self.local.version

    @property
    def has_work(self) -> bool:
        return self.needs_host or self.needs_mod


def _asset(release: dict, name: str) -> Asset | None:
    for a in release.get("assets", []):
        if a.get("name") == name:
            digest = (a.get("digest") or "").removeprefix("sha256:")
            return Asset(name, a["browser_download_url"], digest, int(a.get("size") or 0))
    return None


def _sums(release: dict) -> dict[str, str]:
    """SHA256SUMS.txt of a release, for assets GitHub has no digest for."""
    sums = _asset(release, "SHA256SUMS.txt")
    if not sums:
        return {}
    import urllib.request
    from core import UA
    req = urllib.request.Request(sums.url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = resp.read().decode("utf-8", "replace")
    result = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            result[parts[1].lstrip("*")] = parts[0]
    return result


def mod_integrity(folder: Path) -> tuple[bool, bool]:
    """(modules and manifest valid for Linux, maps/art data valid), from the mod's own manifest."""
    manifest_path = folder / "bbport-native-mod.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False, (folder / "maps-baked").is_dir() and (folder / "art").is_dir()
    integrity = manifest.get("integrity") or {}
    modules_ok, data_ok = bool(manifest.get("module_linux")), True
    for relative, expected in integrity.items():
        path = folder / relative
        ok = path.is_file() and sha256_file(path) == str(expected).lower()
        if relative.startswith("native/"):
            modules_ok = modules_ok and ok
        else:
            data_ok = data_ok and ok
    if "native/hunters_atlas.so" not in integrity:
        modules_ok = False
    data_ok = data_ok and (folder / "art").is_dir() and (folder / "maps").is_dir()
    return modules_ok, data_ok


def merge_settings(user: Path, packaged: Path) -> None:
    """Writes into `packaged` the player's settings.ini plus every key the package's default has and
    the player's file lacks (menu_swap=1 in 0.1.3: without it D-pad right opened the map in menus)."""
    def keys(text: str) -> list[str]:
        return [line.split("=", 1)[0].strip() for line in text.splitlines() if "=" in line]
    mine = user.read_text(encoding="utf-8", errors="replace")
    default = packaged.read_text(encoding="utf-8", errors="replace") if packaged.is_file() else ""
    have = set(keys(mine))
    added = [line.strip() for line in default.splitlines() if "=" in line and line.split("=", 1)[0].strip() not in have]
    text = mine if mine.endswith("\n") or not mine else mine + "\n"
    packaged.parent.mkdir(parents=True, exist_ok=True)
    packaged.write_text(text + "".join(line + "\n" for line in added), encoding="utf-8")


def _extract(archive: Path, dest: Path) -> None:
    """Extracts a zip, refusing paths that leave `dest`."""
    dest = dest.resolve()
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            target = (dest / info.filename).resolve()
            if target != dest and dest not in target.parents:
                raise UpdaterError(tr(f"Ruta no válida en {archive.name}: {info.filename}",
                                      f"Invalid path in {archive.name}: {info.filename}"))
        z.extractall(dest)


def _write_entry(path: Path, text: str) -> None:
    """Writes a menu entry, keeping a NoDisplay=true or Hidden=true the player added (an entry they
    hid stays hidden after updates)."""
    try:
        keep = [line for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip().lower() in ("nodisplay=true", "hidden=true")]
    except OSError:
        keep = []
    path.write_text(text + "".join(line + "\n" for line in keep), encoding="utf-8")


def _desktop_quote(path: Path) -> str:
    text = str(path).replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{text}"'


class Updater:
    def __init__(self, root: Path, log=None, progress=None,
                 fork_repo: str = FORK_REPO, upstream_repo: str = UPSTREAM_REPO,
                 include_prerelease: bool = True):
        self.root = Path(root)
        self._log = log or (lambda message, level="info": None)
        self._progress = progress or (lambda fraction, text="": None)
        self.fork_repo = fork_repo
        self.upstream_repo = upstream_repo
        self.include_prerelease = include_prerelease

    def log(self, message: str, level: str = "info") -> None:
        self._log(message, level)

    def progress(self, fraction: float, text: str = "") -> None:
        self._progress(fraction, text)

    # ------------------------------------------------------------ state
    @property
    def app_dir(self) -> Path:
        return self.root / "app"

    @property
    def appimage(self) -> Path:
        return self.app_dir / APP_NAME

    @property
    def mod_dir(self) -> Path:
        return self.root / "mods" / MOD_FOLDER

    def read_state(self) -> dict:
        try:
            return json.loads((self.root / STATE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def write_state(self, state: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / (STATE_FILE + ".tmp")
        tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.root / STATE_FILE)

    def local_state(self) -> LocalState:
        state = self.read_state()
        intact = bool(self.appimage.is_file() and state.get("appimage_sha256")
                      and self.appimage.stat().st_size == state.get("appimage_size")
                      and os.access(self.appimage, os.X_OK))
        modules_ok, data_ok = mod_integrity(self.mod_dir) if self.mod_dir.is_dir() else (False, False)
        return LocalState(self.root, state.get("version", ""), state.get("base", BASE_RELEASE),
                          int(state.get("revision", 0)), intact, modules_ok and data_ok,
                          self.mod_dir, self.appimage, state)

    # ------------------------------------------------------------ releases
    def releases(self) -> list[LinuxRelease]:
        found = []
        for release in http_json(f"https://api.github.com/repos/{self.fork_repo}/releases?per_page=50"):
            tag = release.get("tag_name", "")
            if not tag.startswith(RELEASE_PREFIX) or release.get("draft"):
                continue
            if release.get("prerelease") and not self.include_prerelease:
                continue
            appimage = _asset(release, APPIMAGE_ASSET)
            modules = next((_asset(release, a["name"]) for a in release.get("assets", [])
                            if MODULES_RE.match(a.get("name", ""))), None)
            if not appimage or not modules:
                continue
            if not appimage.sha256 or not modules.sha256:
                sums = _sums(release)
                appimage.sha256 = appimage.sha256 or sums.get(appimage.name, "")
                modules.sha256 = modules.sha256 or sums.get(modules.name, "")
            if not appimage.sha256 or not modules.sha256:
                continue  # never install what cannot be verified
            version = tag[len(RELEASE_PREFIX):]
            info = _asset(release, "atlas-linux.json")
            found.append(LinuxRelease(tag, version, vtuple(version), bool(release.get("prerelease")),
                                      appimage, modules, MODULES_RE.match(modules.name).group(1),
                                      release.get("html_url", ""), info.url if info else ""))
        found.sort(key=lambda r: r.vtuple)
        return found

    def data_asset(self) -> Asset:
        release = http_json(f"https://api.github.com/repos/{self.fork_repo}/releases/tags/{DATA_TAG}")
        asset = _asset(release, DATA_ASSET)
        if asset and not asset.sha256:
            asset.sha256 = _sums(release).get(DATA_ASSET, "")
        if not asset or not asset.sha256:
            raise UpdaterError(tr(f"No se encontró {DATA_ASSET} verificable en {DATA_TAG}.",
                                  f"No verifiable {DATA_ASSET} in {DATA_TAG}."))
        return asset

    def latest_official_linux(self) -> str:
        """SuperMedo's newest release with a Linux AppImage (what CI builds the edition on)."""
        try:
            releases = [r for r in http_json(f"https://api.github.com/repos/{self.upstream_repo}/releases?per_page=50")
                        if not r.get("draft") and any(a.get("name") == LINUX_APPIMAGE for a in r.get("assets", []))]
            return max(releases, key=lambda r: r["published_at"])["tag_name"] if releases else ""
        except Exception:
            return ""

    def edition_base(self, release: LinuxRelease) -> str:
        if release.info_url:
            try:
                import urllib.request
                from core import UA
                req = urllib.request.Request(release.info_url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    release.base = json.load(resp).get("base") or BASE_RELEASE
            except Exception:
                pass
        return release.base

    def plan(self, force: bool = False, skip_mod: bool = False) -> Plan:
        local = self.local_state()
        releases = self.releases()
        best = releases[-1] if releases else None
        official = self.latest_official_linux()
        base = self.edition_base(best) if best else BASE_RELEASE
        plan = Plan(local, UpstreamInfo(official) if official else None, best,
                    UpstreamInfo(base), ModInfo(best.mod_version) if best else None)
        if not best:
            plan.warning = tr("Todavía no hay una versión de Hunter's Atlas para Linux publicada.",
                              "No Hunter's Atlas Linux release has been published yet.")
            plan.up_to_date = local.host_intact and local.mod_installed
            return plan
        plan.needs_host = force or not local.host_intact or local.state.get("tag") != best.tag
        if not skip_mod:
            modules_ok, data_ok = mod_integrity(self.mod_dir) if self.mod_dir.is_dir() else (False, False)
            plan.needs_data = not data_ok
            plan.needs_mod = force or not (modules_ok and data_ok) or local.state.get("modules_sha256") != best.modules.sha256
        plan.up_to_date = not plan.has_work
        if official and official != base:
            plan.warning = tr(f"SuperMedo publicó {official}; la edición Atlas para esa versión todavía no está "
                              f"disponible (se compila sola en unas horas). La última con el mapa es {best.version} "
                              f"({base}).",
                              f"SuperMedo published {official}; the Atlas edition for it is not available yet (it "
                              f"builds itself within a few hours). The latest with the map is {best.version} ({base}).")
        return plan

    # ------------------------------------------------------------ apply
    def _download(self, asset: Asset, dest: Path, start: float, span: float) -> None:
        self.log(tr(f"Descargando {asset.name} ({asset.size / 2**20:.0f} MB)…",
                    f"Downloading {asset.name} ({asset.size / 2**20:.0f} MB)…"))

        def step(fraction, done, total):
            self.progress(start + span * fraction,
                          tr(f"{asset.name}: {done / 2**20:.0f} de {total / 2**20:.0f} MB",
                             f"{asset.name}: {done / 2**20:.0f} of {total / 2**20:.0f} MB"))
        download(asset.url, dest, asset.sha256, step)
        self.log(tr(f"Verificado (SHA-256) {asset.name}", f"Verified (SHA-256) {asset.name}"), "ok")

    def run(self, plan: Plan) -> str:
        best = plan.best_host
        if not best or not plan.has_work:
            return plan.local.version
        running = running_games()
        if running:
            raise UpdaterError(tr("Cierra el juego antes de actualizar: " + ", ".join(running),
                                  "Close the game before updating: " + ", ".join(running)))
        self.root.mkdir(parents=True, exist_ok=True)
        needed = (best.appimage.size if plan.needs_host else 0) + (best.modules.size if plan.needs_mod else 0)
        needed += 2 * 400 * 2**20 if plan.needs_data else 0
        ensure_free_space(self.root, needed + 200 * 2**20, tr("actualizar Hunter's Atlas", "update Hunter's Atlas"))
        first_install = not (self.root / STATE_FILE).exists()
        if first_install:
            self.carry_over_official_data()
        backup = self.root / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S")
        state = self.read_state()
        with tempfile.TemporaryDirectory(prefix=".atlas-update-", dir=self.root) as work_dir:
            work = Path(work_dir)
            if plan.needs_host:
                part = work / APP_NAME
                self._download(best.appimage, part, 0.0, 0.7)
                part.chmod(part.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                self.app_dir.mkdir(parents=True, exist_ok=True)
                if self.appimage.exists():
                    backup.mkdir(parents=True, exist_ok=True)
                    os.replace(self.appimage, backup / APP_NAME)
                os.replace(part, self.appimage)
                state.update(tag=best.tag, version=best.version, base=best.base,
                             appimage_sha256=best.appimage.sha256, appimage_size=best.appimage.size)
                self.log(tr(f"AppImage instalado: {self.appimage}", f"AppImage installed: {self.appimage}"), "ok")
            if plan.needs_mod:
                self.install_mod(best, plan.needs_data, work, backup)
                state.update(modules_sha256=best.modules.sha256, mod_version=best.mod_version)
            state.setdefault("tag", best.tag)
            state.setdefault("version", best.version)
            if backup.exists():
                (backup / STATE_FILE).write_text(json.dumps(self.read_state(), indent=2) + "\n", encoding="utf-8")
                self.prune_backups(keep=backup)
            self.write_state(state)
        self.enable_mod()
        self.write_desktop_entries()
        self.progress(1.0, tr(f"Hunter's Atlas {best.version} instalado.", f"Hunter's Atlas {best.version} installed."))
        self.log(tr("Listo. Abre «Bloodborne · Hunter's Atlas» desde el menú de aplicaciones.",
                    "Done. Open “Bloodborne · Hunter's Atlas” from the applications menu."), "ok")
        return best.version

    def install_mod(self, best: LinuxRelease, needs_data: bool, work: Path, backup: Path) -> None:
        staged = work / "mod" / MOD_FOLDER
        if needs_data:
            data = self.data_asset()
            archive = work / DATA_ASSET
            self.log(tr(f"Mapas y arte de Hunter's Atlas: vienen en el paquete {DATA_TAG.split('-v')[-1]} de GitHub, "
                        f"idénticos en {best.mod_version}; los módulos y el manifiesto {best.mod_version} van encima.",
                        f"Hunter's Atlas maps and art: from the {DATA_TAG.split('-v')[-1]} package on GitHub, "
                        f"identical in {best.mod_version}; the {best.mod_version} modules and manifest go on top."), "muted")
            self._download(data, archive, 0.7, 0.2)
            self.progress(0.9, tr("Extrayendo mapas y arte…", "Extracting maps and art…"))
            _extract(archive, staged)
            archive.unlink()
        else:
            shutil.copytree(self.mod_dir, staged, symlinks=False)
        modules = work / best.modules.name
        self._download(best.modules, modules, 0.92, 0.04)
        # The package holds "Hunter's Atlas/..." (manifest, native/, config/settings.ini).
        unpacked = work / "modules"
        _extract(modules, unpacked)
        source = unpacked / MOD_FOLDER
        if not (source / "bbport-native-mod.json").is_file():
            raise UpdaterError(tr(f"{modules.name} no contiene «{MOD_FOLDER}/bbport-native-mod.json».",
                                  f"{modules.name} has no “{MOD_FOLDER}/bbport-native-mod.json”."))
        user_settings = self.mod_dir / "config" / "settings.ini"
        for item in source.rglob("*"):
            if item.is_file():
                target = staged / item.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
        if user_settings.is_file():  # the player's map settings stay; new keys come from the package
            merge_settings(user_settings, staged / "config" / "settings.ini")
        modules_ok, data_ok = mod_integrity(staged)
        if not (modules_ok and data_ok):
            raise UpdaterError(tr("El mod preparado no pasa su propia verificación de integridad; no se cambió nada.",
                                  "The prepared mod fails its own integrity check; nothing was changed."))
        self.mod_dir.parent.mkdir(parents=True, exist_ok=True)
        if self.mod_dir.exists():
            backup.mkdir(parents=True, exist_ok=True)
            os.replace(self.mod_dir, backup / MOD_FOLDER)
        os.replace(staged, self.mod_dir)
        self.log(tr(f"Mod Hunter's Atlas {best.mod_version} instalado (módulo Linux verificado).",
                    f"Hunter's Atlas mod {best.mod_version} installed (Linux module verified)."), "ok")

    def carry_over_official_data(self) -> None:
        """First installation: the official build's saves and settings, copied (never moved)."""
        source = official_data_dir()
        if not source.is_dir() or source.resolve() == self.root.resolve():
            return
        for name in FIRST_COPY:
            src, dst = source / name, self.root / name
            if not src.exists() or dst.exists():
                continue
            if src.is_dir():
                shutil.copytree(src, dst, symlinks=True)
            else:
                shutil.copy2(src, dst)
            self.log(tr(f"Copiado de {source}: {name}", f"Copied from {source}: {name}"), "muted")
        self.log(tr("Las partidas de la edición Atlas son una copia: lo que juegues aquí no cambia las de la versión oficial.",
                    "The Atlas edition's saves are a copy: playing here does not change the official build's saves."), "warn")

    def enable_mod(self) -> None:
        """mods.json: Hunter's Atlas in the order and not disabled; other mods as they were."""
        path = self.root / "mods.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
        order = [m for m in data.get("order", []) if isinstance(m, str)]
        disabled = [m for m in data.get("disabled", []) if isinstance(m, str) and m != MOD_FOLDER]
        if MOD_FOLDER not in order:
            order.append(MOD_FOLDER)
        data.update(order=order, disabled=disabled)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def write_desktop_entries(self) -> None:
        apps = xdg_data_home() / "applications"
        apps.mkdir(parents=True, exist_ok=True)
        game = (
            "[Desktop Entry]\nType=Application\nName=Bloodborne · Hunter's Atlas\n"
            "Comment=Bloodborne (bbport, Linux) with the Hunter's Atlas map\n"
            f"Exec=env BB_DATA_DIR={_desktop_quote(self.root)} {_desktop_quote(self.appimage)}\n"
            "Icon=applications-games\nCategories=Game;\nTerminal=false\n")
        _write_entry(apps / DESKTOP_GAME, game)
        if getattr(sys, "frozen", False):
            installed = self.app_dir / UPDATER_NAME
            current = Path(sys.executable).resolve()
            if current != installed.resolve():
                self.app_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(current, installed)
                installed.chmod(installed.stat().st_mode | stat.S_IXUSR)
            updater = (
                "[Desktop Entry]\nType=Application\nName=Hunter's Atlas Updater\n"
                "Comment=Update Hunter's Atlas for Linux\n"
                f"Exec={_desktop_quote(installed)} --port {_desktop_quote(self.root)}\n"
                "Icon=system-software-update\nCategories=Game;Utility;\nTerminal=false\n")
            _write_entry(apps / DESKTOP_UPDATER, updater)
        self.log(tr(f"Accesos creados en {apps}", f"Shortcuts written to {apps}"), "muted")

    def prune_backups(self, keep: Path) -> None:
        """One backup: an AppImage is about 900 MB."""
        for old in sorted((self.root / "backups").iterdir()):
            if old.is_dir() and old != keep:
                shutil.rmtree(old, ignore_errors=True)

    def restore(self) -> str:
        backups = sorted(p for p in (self.root / "backups").glob("*") if p.is_dir()) \
            if (self.root / "backups").is_dir() else []
        if not backups:
            raise UpdaterError(tr("No hay ningún backup que restaurar.", "There is no backup to restore."))
        running = running_games()
        if running:
            raise UpdaterError(tr("Cierra el juego antes de restaurar: " + ", ".join(running),
                                  "Close the game before restoring: " + ", ".join(running)))
        latest = backups[-1]
        if (latest / APP_NAME).is_file():
            os.replace(latest / APP_NAME, self.appimage)
        if (latest / MOD_FOLDER).is_dir():
            if self.mod_dir.exists():
                shutil.rmtree(self.mod_dir)
            os.replace(latest / MOD_FOLDER, self.mod_dir)
        state = {}
        if (latest / STATE_FILE).is_file():
            state = json.loads((latest / STATE_FILE).read_text(encoding="utf-8"))
            self.write_state(state)
        shutil.rmtree(latest, ignore_errors=True)
        self.write_desktop_entries()
        version = state.get("version", "?")
        self.log(tr(f"Restaurado: {version}", f"Restored: {version}"), "ok")
        return version
