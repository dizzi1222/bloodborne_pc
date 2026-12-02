# Nexus page — Hunter's Atlas (bbport, Windows)

> Paste-ready copy of the mod page description. Keep this file in sync whenever the
> page changes so the wording, file names and versions do not drift again.

---

🗺️ **Hunter's Atlas — in-game map for Bloodborne on bbport (Windows)**

A fullscreen in-game map for Bloodborne, loaded as a native mod instead of a separate launcher.

**✨ What it is**

Hunter's Atlas 3.1 (by MikeTat1988) adapted as a native mod for the modern bbport Windows port by Supermedo. It draws the full navigation map inside the game:

- 📍 Current position and facing
- 🏛️ Area floors and lamps
- 💎 Optional pickup and boss markers
- 🔍 Pan and zoom
- ⚡ Optional fast travel between discovered lamps

**📋 What you need**

- Windows 10/11 x64
- bbport 1.9.8.6 (Supermedo's Windows port) with the matching native-mod host from this page. Still on 1.9.8.4? Either use the 1.9.8.4 host (optional file) or update bbport and let the updater reapply the host.
- A clean Bloodborne 1.09 executable (`eboot.bin`)

👉 Install the host patch first, then the mod.

**👾 Installation (updater method, recommended)**

No compiling, no PowerShell, no execution-policy prompts, no console window.

1. Download **`Hunters-Atlas-Updater.zip`** (file on this page, or from the Atlas host release on GitHub).
2. Extract it anywhere. Inside `bbport-windows` — or `bbport-windows\mods\Hunter's Atlas` — is ideal: the app detects the installation from its own folder.
3. Run **`HuntersAtlasUpdater.exe`**. English or Spanish, following the Windows language (`--lang en|es` overrides it).
4. It shows your installed bbport, whether the Atlas host is active, the latest official bbport and the newest host built for it. Press **Update to …** when offered:
   - bbport already current → only the host is downloaded (~60 MB).
   - New bbport out but its host is not built yet → nothing is touched; it tells you which version is supported.
5. Every change verifies SHA-256, writes a `host-backup-atlas-<timestamp>` folder and keeps your saves, settings, mods and FSR/DLSS/Seamless files.
6. Install the mod: extract `Hunters-Atlas-0.1.3-bbport-mod.zip` into `bbport-windows\mods\Hunter's Atlas`.

**Restore backup** in the app rolls back the last host change.

**🚀 Installation (old method)**

⚠️ This is not just a file mod. Don't put it in `dvdroot_ps4` or in the game folder. It goes in `mods\Hunter's Atlas`.

Requires the host that matches your bbport version. If you have another version, don't apply the host patch.

1️⃣ **Install the host patch**

```
powershell -ExecutionPolicy Bypass -File .\apply-host.ps1 -Port "C:\Games\Bloodborne\bbport-windows"
```

2️⃣ **Install the mod**

Extract `Hunters-Atlas-0.1.3-bbport-mod.zip` into `bbport-windows\mods\Hunter's Atlas`.

**♻️ Uninstall**

Untick the mod or delete its folder. To undo the host patch, copy back the files from `host-backup-atlas-<timestamp>\`.

**⚠️ Updating bbport**

- **With the updater:** handled. It updates bbport and reapplies the matching host in one step.
- **With the launcher's one-click update:** the official `run.py`, `scripts/mods.py` and `bin/bb-probe.exe` come back. Stock bbport can't load native mods, so Hunter's Atlas stops working — the game itself keeps running normally. Run `HuntersAtlasUpdater.exe` afterwards to restore the host.

**🎮 Controls**

| Action | Keyboard / mouse | Controller |
| --- | --- | --- |
| Open / close map | `M` | `L3` (click left stick), the Map tile in the quick menu, or your remapped button |
| Move pointer | Mouse | Left stick |
| Pan | Drag | Right stick |
| Zoom | Wheel or `+` / `-` | `L2` / `R2` |
| Previous / next lamp | `Q` / `E` | `L1` / `R1` |
| Confirm | Click or `Enter` | Cross / A |
| Back | `Escape` | Circle / B |
| Recenter | `Home` | Triangle / Y |
| Elevation shading | `H` | Square / X |
| Passage view (illustrated maps) | `V` | `R3` (click right stick) |
| Atlas settings | `F1` while the map is open | — |

ℹ️ The confirm glyph follows the game's region/confirm setting. Undiscovered lamps are hidden and cannot be selected.

ℹ️ While the map is open the game keeps running underneath, but the mod only takes the buttons the map actually uses. Everything else still reaches the game. The map releases the mouse automatically while open (no `F7` needed) and locks the camera again when it closes. The pointer is hidden while the controller is used and appears as soon as the mouse or keyboard is used. The map shortcut (L3 by default) also closes the map with a short tap.

⚡ Fast travel uses the game's own return-point and stage-loading calls and is disabled if the executable does not match. If a request is rejected, the map stays open and no second request is sent.

**📦 Files**

| File | Contents |
| --- | --- |
| `Hunters-Atlas-0.1.3-bbport-mod.zip` | The mod: `hunters_atlas.dll`, map data, art, settings, manifest, licence and corresponding source |
| `Hunters-Atlas-Updater.zip` | `HuntersAtlasUpdater.exe` + `Update-Hunters-Atlas.bat` + PowerShell fallback + README. Updates bbport safely and installs/repairs the matching host. |
| Host patch for **bbport 1.9.8.6** | Native-mod loader (`bb-probe.exe`), `run.py`, `scripts/native_mods.py`, `scripts/mods.py`, `apply-host.ps1`; updates `bbport-files.json`. Built by CI for bbport 1.9.8.6. |
| `Hunters-Atlas-0.1.2-bbport-host-1.9.8.4-atlas.3.zip` | Same host patch, for bbport 1.9.8.4. |

The host adds `Bloodborne.exe`, `scripts\native_mods.py` (new file), `bin\bb-probe.exe` and the runtime DLLs it is built with.

**❔ FAQ**

**Q: Is it working with BB Port version 1.9.8.6?**

Yes. The 1.9.8.6 host is the current main file, and `HuntersAtlasUpdater.exe` keeps bbport and the host in sync. The mod is the same one: only the host patch has to match your bbport version.

**Q: Do I have to compile anything?**

No. The host is built in GitHub Actions for each bbport release; the updater downloads the prebuilt binaries and verifies their SHA-256.

**Q: Is it compatible with the "Nocturn" seamless co-op launcher?**

Not officially. I currently have no plans to adapt or integrate Hunter's Atlas into projects outside the BB Port ecosystem.

Hunter's Atlas was developed primarily to satisfy my own needs and interests. I never intended to turn it into a universal compatibility project or pursue recognition for it.

Compatibility with other launchers, frameworks, or third-party projects is ultimately up to their respective modders and anyone ambitious enough to take on that work. They're welcome to explore their own integrations, but maintaining them is outside the scope of this project.

**Q: Can I swap L3 and D-pad right? (L3 switches weapons, D-pad right opens the map)**

Yes, with two lines in `bbport-windows\input.ini` (no new mod or host needed). Replace the controller lines with:

```ini
l3 = pad_right
pad_right = l3
```

Save, then press **F8** in game (or restart Bloodborne). Make sure the Atlas shortcut is set to **Click L3** (Atlas settings with `F1`, or `controller=3` in `mods\Hunter's Atlas\config\settings.ini`).

Now **L3 switches your right-hand weapon** and **D-pad right opens/closes the map in gameplay**. In menus D-pad right only navigates and never opens the map. This needs mod **0.1.3** with host **1.9.8.6-atlas.5** or newer; older hosts open the map over the level-up screen.

To undo, swap the two lines back or restore the `input.ini.before-atlas-swap-*.bak` backup.

**📜 Credits and licence**

Hunter's Atlas 3.1: MikeTat1988 and contributors, https://github.com/MikeTat1988/HuntersAtlas

bbport (Bloodborne for Windows): Supermedo and contributors, https://github.com/Supermedo/bloodborne_pc

bbport native-mod adaptation: dizziRD (`dizzi1222` on GitHub)

GPL-2.0-or-later. Corresponding source for the mod and the host patch is inside `Hunters-Atlas-0.1.3-bbport-mod.zip` under `source/`. The host patch and the upstream pull request are linked there. No Bloodborne game files, saves or FromSoftware assets beyond the original Atlas map data are included.

Not affiliated with Sony, Bandai Namco or FromSoftware. Bloodborne is a trademark of its owners.
