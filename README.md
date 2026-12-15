# ImageDesk

A small, local Windows desktop photo-management application combining batch image conversion and keyboard-driven image sorting. Python/Tkinter, Pillow and pillow-heif; no server, account or uploads.

## Workspaces

- **Convert images:** batch-convert HEIC/HEIF and other common image files to JPEG, PNG or WebP, with adjustable quality, a progress log and verification.
- **Sort images:** view images one at a time and file them into configurable destination folders with keyboard shortcuts. Move, copy, skip and undo are supported.

## Quick start (Windows)

1. Install [64-bit Python 3.12](https://www.python.org/downloads/) (3.11–3.13 are targeted; select the standard Tcl/Tk option).
2. Clone this repository, or use **Code → Download ZIP**, and extract it to a permanent folder, e.g. `C:\Tools\ImageDesk`.
3. Double-click `setup.bat` once. It creates a project-specific virtual environment and installs the dependencies.
4. Double-click `Launch_ImageDesk.bat` whenever you want to use the app. For troubleshooting, `run_debug.bat` displays Python errors in a console.

Alternatively, in PowerShell from the project directory:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m imagedesk
```

## Convert images

Choose a source folder and a separate existing output folder. Choose JPEG, PNG or WebP. Enable **Only convert HEIC / HEIF files** if you do not want to process all supported formats. Select quality and click **Convert & verify**. PNG uses lossless compression (0–9 controls compression effort, not image quality); JPEG presets are Low=30, Medium=60, High=85, Perfect=100 (maximum JPEG quality, still lossy). Lossless WebP is optional. Output collisions append ` (1)`, ` (2)`, etc., including when source files share a stem. Re-running conversion produces new files, not overwrites. EXIF orientation is normalized; EXIF/color profile preservation is best effort. JPEG transparency is flattened onto white.

Conversion uses a background worker. Cancel stops between files; completed output remains. Source files are not deleted. Each completed record is written to a `.imagedesk-*.json` manifest in the output directory. **Verify only** checks output decoding, file format, dimensions, checksum and original file size/mtime against the record. Matching outputs without a manifest record are labeled **untracked**, not verified. Failed or missing outputs can cause source files to be copied into `Unsuccessful/`. The log can be saved independently. Keep the manifest with the converted files for repeat verification.

Supported input extensions: HEIC, HEIF, JPEG/JPG, PNG, WebP, BMP, TIFF/TIF and GIF. Only top-level files are scanned. The primary still/first frame is exported; Live Photo videos, animation, auxiliary HEIF images, HDR fidelity and complete multi-page TIFF export are not supported. `_live.HEIC` files are attempted and identified in the log, not automatically discarded. Unrecognized or corrupt files are logged. HEIC depends on the platform's pillow-heif wheel.

## Sort images

1. Choose the source folder. Open **Sort images**.
2. Select the default Left or Right row and click **Change folder…** to assign or change its destination without changing its key. To change a key, click **Edit** (or double-click the row), choose a key from the dropdown, or click **Capture key** and press the desired physical key once the listening area is active. Use **Browse…** or type a folder path, then **Save**. Use **+ Add** for more mappings. The selected row displays its full destination path. Duplicate shortcuts and destinations equal to the source are rejected. Destinations must already exist and may be anywhere on accessible disks, including subfolders of the source. The folder picker can create them. Existing mappings are retained between launches.
3. Choose **Move originals** or **Copy (keep originals)** and press **Start sorting**.
4. With the image preview focused, press the relevant shortcut. The file is safely copied to a unique destination; move mode then removes the source only after verifying the copy. The next image appears. The selected destination can also be used with the on-screen button.

| Key | Action |
|---|---|
| Left / Right | Default destination shortcuts (configurable) |
| Up / Down, A–Z, 0–9, F1–F12 | Additional assignable single-key shortcuts |
| Space | Skip without changing the file |
| Backspace | Undo the last move, copy or skip |
| Esc | Exit full screen, or pause shortcuts in the setup view |

Undo is deliberately session-local. It refuses to overwrite a newly created original or undo an externally modified destination. A refresh/restart or application exit clears the undo history. For important originals, start with copy mode. Sorting works with a snapshot of top-level files sorted by filename. Restart to include files added later. Conversion and sorting run in separate workspaces; conversion outputs are not automatically selected as the sorting source. Settings are stored in `%LOCALAPPDATA%\ImageDesk\settings.json`.

### Full screen photo sorting

After choosing the source and destination shortcuts, click **Full screen** below the preview. You can do this before starting a session or while sorting. The photo fills the available screen, centered on black, with the complete image visible (no cropping or stretching). Smaller photos are enlarged in full screen; high-resolution photos are no longer limited to a 2,400-pixel preview. The toolbar, cursor, and setup controls are hidden.

Use the same destination hotkeys, Space to skip, and Backspace to undo. Press Escape to return to setup. Your current photo, sorting position, and undo history are preserved. Hotkeys pause on return to setup for safety; enter full screen again or resume hotkeys to continue. F11 remains available as a custom destination shortcut.

## Build a standalone Windows executable

Double-click `build_windows.bat` on Windows. PyInstaller will produce `dist\ImageDesk\ImageDesk.exe` and supporting files; keep the whole `dist\ImageDesk` directory together. This is an unsigned local build. The source package is not a prebuilt executable.

## Tests and development

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

`imagedesk/core.py` implements conversion and file operations; `imagedesk/gui.py` implements the Tkinter interface. GitHub Actions includes a Windows test matrix. The automated HEIC test requires pillow-heif and is skipped when that dependency is unavailable. The fullscreen and shortcut editor GUI regression tests require a Tk display; they are skipped when a display is unavailable.

## Status

Version 0.1.3 fixes Windows Num Lock interfering with shortcut capture and sorting, and adds a key dropdown and dedicated capture area. All four arrow keys and independent destination-folder editing remain available. Full screen photo sorting remains available. Developed and smoke-tested on Linux with a virtual Tk display; Windows-specific launcher and native HEIC support require validation on Windows. Never run concurrent conversion jobs against the same output manifest. Do not edit or move source/destination files in another program during a sorting action. No automatic deletion of converted originals.
