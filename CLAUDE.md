# CLAUDE.md

Guidance for working in this repo. Read this before making changes.

## What this is

**Money Tracker** — an offline Android expense tracker, pure Python on **Flet**. Runs
locally on the phone, no internet, no backend API. Desktop is used only for development.

## Golden rules

1. **Pure-Python dependencies only.** The APK must build cleanly, so avoid packages with
   native/C deps (no Pillow, fpdf2, pandas, etc.). PDF export is a hand-written writer
   ([money_tracker/services/pdf.py](money_tracker/services/pdf.py)); image work uses stdlib.
   Current deps: `flet`, `openpyxl`, `flet-camera`, `flet-permission-handler` — all pinned
   to `==0.85.2` (the Flet 1.0-era API) in [pyproject.toml](pyproject.toml) and
   [requirements.txt](requirements.txt).
2. **Never break desktop/preview.** Flutter-backed extensions (camera, permission-handler)
   only work in a real APK. Gate every use behind a **lazy import inside try/except** so
   `flet run` and headless smoke tests keep working. See `_request_all_files_access` in
   [money_tracker/app.py](money_tracker/app.py) and `_on_capture_image` in the add-expense
   view for the pattern.
3. **UI never touches SQLite directly.** Go UI → Repository → SQLite. Business logic lives
   in services.
4. **Verify headlessly before claiming done.** `python -c "import money_tracker.app"` plus a
   targeted smoke test of the changed logic. Don't rely on the APK round-trip to catch bugs.

## Architecture

```
UI (Flet views)  ->  Repositories (data access)  ->  SQLite
        \-> Services (export, pdf)  -/
Cross-cutting: config (paths) + core (logging -> Admin Console)
```

- **config** ([config.py](money_tracker/config.py)) — resolves writable paths. On Android it
  prefers a top-level browsable folder `/storage/emulated/0/MoneyTracker` (needs "All files
  access"), else falls back to the app-private `FLET_APP_STORAGE_DATA` dir. The
  `_android_shared_dir()` guard checks `ANDROID_DATA`/`ANDROID_ROOT` so Windows never
  mis-resolves `/storage/...` to a drive-relative path. Desktop uses `<repo>/storage`.
- **data** — `database.py` (connection + idempotent `schema.sql`), repositories
  (`accounts`, `transactions`, `categories`, `settings`, `preferences`). Tables: accounts,
  categories, transactions, account_log, settings, preferences.
- **services** — `export.py` (csv/json/html via stdlib, xlsx via openpyxl, pdf via `pdf.py`),
  `pdf.py` (Courier base-14 PDF table writer).
- **ui** — `app_shell.py` (bottom NavigationBar + view switching), `theme.py`, `charts.py`,
  `views/`.

## Charts (no native deps)

Flet 0.85 ships **no chart controls** (`ft.PieChart`/`BarChart`/`LineChart` don't exist) and
matplotlib is banned (native deps). Charts are hand-drawn in
[money_tracker/ui/charts.py](money_tracker/ui/charts.py), shared by the dashboard and reports:
- **Donut** — stroked `flet.canvas` arcs form a ring; one `cv.Arc(..., use_center=False,
  paint=Paint(style=STROKE, stroke_width=thickness))` per slice, angles in radians from `-pi/2`.
- **Bar chart** — plain Containers sized by value.

Both take a `money` formatter so they stay currency-agnostic. `flet.canvas` works in the APK.
Time-series buckets (day/week/month) come from `TransactionRepository.spending_over_time`.

## Flet 0.85.2 API quirks (the ones that bite)

This is the Flet **1.0-era** API, different from older 0.2x tutorials:

- Entry point is `ft.run(main)` — **not** `ft.app`. `main` may be `async`.
- Buttons take `content=` for the label — **not** `text=`. e.g. `ft.FilledButton(content="Save")`.
- `ft.Alignment.CENTER` — **not** `ft.alignment.center`. `ft.BoxFit` — not `ImageFit`.
- `Dropdown(on_select=...)` — **not** `on_change`. (But `NavigationBar` still uses `on_change`.)
- Dialogs: `page.show_dialog(dlg)` / `page.pop_dialog()` — no `page.open`/`page.close`.
- `TextField(prefix=<control>)` — not `prefix_text`. `dropdown.Option(key=, text=)`.
- `ft.Padding(left=, top=, right=, bottom=)`. `PopupMenuItem(content=str)`.
- `page.clipboard.set(...)` is **async** — must be `await`ed (a missing await is a silent no-op).
- `ft.Image(src=...)` — `src` is required.

## Camera + permissions (APK-only)

- `flet-camera`: enumerate with `Camera.get_available_cameras()`, pick the BACK lens, then
  **`await camera.initialize(description=back, resolution_preset=ResolutionPreset.HIGH,
  enable_audio=False)`** before `take_picture()`. Skipping `initialize()` → "Camera is not
  initialized" and a blank preview.
- `flet-permission-handler`: append a `PermissionHandler` to `page.services`, give the client
  a moment (`await asyncio.sleep(0.2)`), then `get_status` / `request`. Storage uses
  `Permission.MANAGE_EXTERNAL_STORAGE`; camera uses `Permission.CAMERA`.

## Building the APK

One-command wrapper: [build_apk.ps1](build_apk.ps1)

```powershell
.\build_apk.ps1            # build only
.\build_apk.ps1 -Install   # build + adb install -r to a USB phone
```

Toolchain gotchas baked into the wrapper:
- `PYTHONUTF8=1` — Flet's spinner (`●`) crashes on Windows cp1252 without it.
- **JDK 17** (`C:\dev\jdk17`) — system JDK 25 breaks Gradle.
- Android SDK at `C:\dev\android-sdk` (needs platform/build-tools 36).
- flet pins **Flutter 3.41.7**; first build of a new version is slow and may prompt
  `Proceed? [y/n]` — the wrapper pipes `y`.
- Installing to Xiaomi/MIUI needs USB debugging + "Install via USB"; you may have to approve
  an on-phone prompt (`INSTALL_FAILED_USER_RESTRICTED`).

## Dev workflow

```powershell
.\.venv\Scripts\Activate.ps1
flet run              # desktop window, hot reload
flet run --android    # live preview on a phone over the network (camera/storage NOT exercised)
```

Camera size and the shared storage folder can only be verified in a **real APK**, not preview.

## Conventions

- Comments explain **why**, not what; match the terse, purposeful style already in the files.
- Keep the UI alive on errors — wrap risky operations (exports, extension calls) in try/except
  and surface failures as inline feedback, never a crash.
- `_safe_update(control)` swallows updates on controls not yet attached to the page.
