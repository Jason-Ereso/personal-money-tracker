# Money Tracker

Offline Android expense tracker built in **Flet** (pure Python). Runs locally on the
phone, no internet required. See [`docs/money-tracker-design.md`](docs/money-tracker-design.md)
for the full design, and [`CLAUDE.md`](CLAUDE.md) for contributor/agent guidance.

## Features

- **Log expenses** — item, category, amount, source account, and an **image** from the
  **camera or gallery**.
- **Multiple accounts** (cash, GCash, BPI, GoTyme savings/everyday, …) — add/rename anytime,
  every change logged.
- **Inter-account transfers** (ATM withdrawal, e-wallet → bank) and **delete/undo** of
  expenses with a balance refund — both recorded in the account history.
- **Dashboard** — total balance, spent today, customizable (reorderable) widgets, per-item
  balance masking, a top-categories donut, and recent expenses.
- **Daily spending-limit** and **negative-balance** warnings.
- **Reports & Export** — filter by date / account / category, a collapsible **Charts** section
  (category donut + spending-over-time bars), expandable preview, and export to **CSV, Excel,
  HTML, JSON, PDF**. Reports include expenses, transfers and refunds with a Type column; the
  headline total stays spending-only.
- **Charts without native deps** — donut and bar charts are hand-drawn with `flet.canvas`
  (Flet ships no chart controls), so the APK stays pure-Python.
- **100% offline**, all data on-device.

## Setup (Windows)

```powershell
# 1. Create a virtual environment
python -m venv .venv

# 2. Activate it
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
python -m pip install -r requirements.txt
```

## Run (desktop, for development)

```powershell
flet run
```

This opens the app in a desktop window with hot reload — fast for development.

## Live preview on a phone (over the network)

```powershell
flet run --android
```

Fast way to test UI changes on the actual device. Note: Flutter-backed features (**camera**)
and the Android **shared-storage** folder are only exercised in a real APK, not the preview.

## Build an Android APK

Use the wrapper — it sets up the toolchain (JDK 17, Android SDK, UTF-8) so a build is one command:

```powershell
.\build_apk.ps1            # build only  -> build\apk\money-tracker.apk
.\build_apk.ps1 -Install   # build, then adb-install to a USB-connected phone
```

Equivalent raw command, if you want to run and watch it yourself:

```powershell
$env:PYTHONUTF8       = '1'                            # avoid Windows cp1252 spinner crash
$env:PYTHONIOENCODING = 'utf-8'
$env:JAVA_HOME        = 'C:\dev\jdk17\jdk-17.0.19+10'  # JDK 17 (system JDK 25 breaks Gradle)
$env:ANDROID_HOME     = 'C:\dev\android-sdk'
$env:ANDROID_SDK_ROOT = 'C:\dev\android-sdk'
$env:Path             = 'C:\dev\android-sdk\platform-tools;' + $env:Path

.\.venv\Scripts\flet.exe build apk --verbose
```

Requirements / gotchas: Flutter + Android SDK (platform & build-tools 36), **JDK 17** (not the
system JDK 25). The first build of a new Flutter version is slow and may prompt
`Proceed? [y/n]` (the wrapper answers it). Installing to android needs USB debugging +
"Install via USB" enabled, and you may have to approve an on-phone install prompt.

## Architecture

Layered, so UI never talks to SQLite directly:

```
UI (Flet views)  ->  Repositories (data access)  ->  SQLite
        \-> Services (business logic)  -/
Cross-cutting: config (paths) + core (logging -> Admin Console)
```

## Project layout

```
.
├── main.py                          # entry point -> ft.run(main)
├── pyproject.toml                   # project + flet build metadata
├── requirements.txt
├── docs/
│   └── money-tracker-design.md      # flowchart, data model, feature spec
└── money_tracker/
    ├── app.py                       # bootstrap: config + logging + db + UI
    ├── config.py                    # paths, constants, defaults
    ├── core/
    │   ├── log_buffer.py            # ring-buffer logging handler
    │   └── logging_setup.py         # stdout + ring buffer + rotating file
    ├── models/                      # dataclasses (Account, Transaction, ...)
    ├── data/
    │   ├── database.py              # connection + schema init
    │   ├── schema.sql               # DDL (idempotent)
    │   └── repositories/            # accounts, transactions, categories, settings, preferences
    ├── services/
    │   ├── export.py                # CSV/Excel/HTML/JSON/PDF export
    │   └── pdf.py                   # pure-Python PDF table writer
    ├── ui/
    │   ├── theme.py                 # Material theme (green seed)
    │   ├── charts.py                # canvas donut + bar chart (shared by dashboard & reports)
    │   ├── app_shell.py             # bottom NavigationBar + view switching
    │   └── views/                   # dashboard, add-expense, accounts, reports, console
    └── utils/
        └── formatting.py            # currency formatting
```

All runtime data (SQLite DB, logs, images, exports) lives under a writable storage dir:
`storage/` during desktop dev, and on Android a top-level **`/storage/emulated/0/MoneyTracker`**
folder so you can browse it from a file manager (requires the "All files access" permission
granted at first launch; otherwise it falls back to the app-private dir).
