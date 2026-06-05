# Money Tracker — Design Draft

> Offline Android expense tracker. Built in **Flet** (pure Python), runs locally on
> the phone, no internet required. Data stored in a local **SQLite** database.
>
> Status: **draft / v1 scope**. AI assistant deferred to Phase 2.

---

## 1. App flowchart

```mermaid
flowchart TD
    Start([Open App]) --> Dash[Dashboard / Home]

    Dash --> A[Add Expense]
    Dash --> B[Manage Accounts]
    Dash --> C[View Logs]
    Dash --> D[Reports & Export]
    Dash --> F[Admin Console]

    %% --- Add Expense flow ---
    A --> A1[Enter: item/product]
    A1 --> A2[Pick category]
    A2 --> A3[Enter amount]
    A3 --> A4[Attach image - optional]
    A4 --> A5[Select source account<br/>cash / gcash / bpi / gotyme-everyday ...]
    A5 --> A6{Today's spend + amount<br/>over daily limit?}
    A6 -- Yes --> A7[Warn: daily limit exceeded<br/>show today's total vs limit]
    A6 -- No --> A8[Save expense]
    A7 --> A7b{Continue anyway?}
    A7b -- No --> A
    A7b -- Yes --> A8
    A8 --> A9[Deduct from account balance]
    A9 --> A10[Write to Transaction Log]
    A10 --> Dash

    %% --- Accounts flow ---
    B --> B1[List accounts & balances]
    B1 --> B2[Add account]
    B1 --> B3[Rename account]
    B1 --> B4[Adjust / top-up balance]
    B1 --> B5[Archive account]
    B2 & B3 & B4 & B5 --> B6[Write to Account Log]
    B6 --> Dash

    %% --- Logs ---
    C --> C1[Filter by date / category / account]
    C1 --> C2[View transaction history]
    C2 --> Dash

    %% --- Reports / Export ---
    D --> D1[Aggregate: day / month / year]
    D1 --> D2[Charts: by category, by account, trend]
    D2 --> D3{Export?}
    D3 -- Yes --> D4[Choose format:<br/>Excel / CSV / HTML / JSON / PDF]
    D4 --> D5[Generate & save file]
    D3 -- No --> Dash
    D5 --> Dash

    %% --- Admin / Debug Console ---
    F --> F1[Live log stream<br/>terminal-style, monospace]
    F1 --> F2[Filter by level<br/>DEBUG / INFO / WARN / ERROR]
    F2 --> F3[Clear / Copy / Export logs]
    F3 --> Dash

    %% --- Local storage ---
    A10 -. read/write .-> DB[(Local SQLite DB)]
    A9 -. .-> DB
    B6 -. .-> DB
    C1 -. .-> DB
    D1 -. .-> DB
```

---

## 2. Data model (SQLite)

The multi-account requirement (e.g. GoTyme **Savings** + **Everyday**, add/rename anytime,
all changes logged) means **accounts are their own table**, never a hardcoded dropdown.

### `accounts`
| field        | type    | example                |
|--------------|---------|------------------------|
| id           | int PK  | 1                      |
| name         | text    | "GoTyme - Everyday"    |
| type         | text    | bank / e-wallet / cash |
| balance      | real    | 2500.00                |
| is_archived  | bool    | false                  |
| created_at   | datetime| ...                    |

### `categories`
| field | type   | example          |
|-------|--------|------------------|
| id    | int PK | 1                |
| name  | text   | "Food"           |
| icon  | text   | optional         |

### `transactions` (the expense log)
| field        | type    | example                  |
|--------------|---------|--------------------------|
| id           | int PK  | 101                      |
| item         | text    | "Lunch - chicken rice"   |
| category_id  | int FK  | -> Food                  |
| amount       | real    | 85.00                    |
| account_id   | int FK  | -> GoTyme Everyday       |
| image_path   | text    | /images/101.jpg          |
| note         | text    | optional                 |
| created_at   | datetime| timestamp                |

### `account_log` (audit trail for account changes)
| field      | type    | example                                            |
|------------|---------|----------------------------------------------------|
| id         | int PK  | 1                                                  |
| account_id | int FK  | -> 1                                               |
| action     | text    | created / renamed / balance_adjusted / archived    |
| old_value  | text    | "1000.00" or "GoTyme"                              |
| new_value  | text    | "2500.00" or "GoTyme - Everyday"                  |
| created_at | datetime| timestamp                                          |

### `settings` (app-wide preferences, single row)
| field            | type | example  |
|------------------|------|----------|
| daily_limit      | real | 300.00   |
| daily_limit_on   | bool | true     |
| currency         | text | "PHP"    |

**Key idea:** "total current money" is **not** a separate input — it's the
`SUM(balance)` of all non-archived accounts. Topping up an account is a logged
`balance_adjusted` event. This keeps balances and history consistent.

### Daily spending limit
- User sets an optional **daily limit** (e.g. 300/day) in Settings.
- On **Add Expense**, compute `today_total = SUM(amount) WHERE date(created_at) = today`.
- If `today_total + new_amount > daily_limit`, show a **warning** with today's total
  vs the limit, and let the user **continue anyway** or cancel.
- It is a **soft warning only** — it never hard-blocks the expense, and it is based on
  *total daily spend across all accounts*, not on any single account balance.
- Account balances may still go negative if the user keeps spending; that is allowed.

---

## 3. Feature mapping

| Requested feature                                      | Covered by                                  |
|--------------------------------------------------------|---------------------------------------------|
| Input money spent (item, category, amount, image, source) | Add Expense flow -> `transactions`       |
| Logging of money spent                                 | `transactions` + Logs screen                |
| Input total current money across accounts              | `accounts` balances (manual, logged)        |
| Dashboard: per day / month / year                      | Reports: aggregate queries + charts         |
| Export: Excel / CSV / HTML / JSON / PDF                | Export module (see below)                   |
| Multiple bank accounts, add/rename anytime, logged     | `accounts` + `account_log`                  |
| Daily spending limit warning                           | `settings.daily_limit` + Add Expense check  |
| Admin / debug console (terminal-style logs)            | `logging` + in-app console (see 5c)         |
| AI assistant                                           | **Phase 2** (deferred)                      |

---

## 4. Export module

All offline, pure Python:

- **CSV / Excel / JSON / HTML** — `pandas` (`to_csv`, `to_excel`, `to_json`, `to_html`)
- **PDF** — `reportlab` or `weasyprint` (render an HTML report to PDF)

Export scope options: by date range, by account, by category, or full history.

---

## 5. Tech stack

| Concern        | Choice                                  |
|----------------|-----------------------------------------|
| Language       | Python                                  |
| UI / framework | **Flet** (builds a real offline APK)    |
| Local storage  | SQLite (`sqlite3` stdlib)               |
| Charts         | Flet built-in charts / matplotlib       |
| Export         | pandas + reportlab/weasyprint           |
| Editor         | VS Code                                 |
| Build          | `flet build apk` (needs Android SDK + Flutter SDK) |

---

## 5b. Target device & responsive design

Primary device: **POCO F7 Pro** — 6.67", 1440 x 3200 (2K), ~526 ppi, 120Hz AMOLED,
20:9 aspect ratio.

**Important:** Flet/Flutter lays out in **density-independent logical pixels (dp)**, not
raw hardware pixels. The phone's high pixel ratio (~3x) means the *logical* canvas is
roughly **~480 dp wide x ~1067 dp tall**. So we design to ~480 dp width and never
hardcode `1440`. The framework renders crisply at 526 ppi automatically.

Design rules derived from the specs:

| Spec | Design implication |
|------|--------------------|
| 526 ppi, 3x density | Use dp + vector icons; auto-scales. Down-scale captured images (e.g. max 1080px, JPEG ~80%) before storing to save space. |
| 20:9 tall aspect | Vertical, scrollable screens. Put primary nav in a **bottom NavigationBar** within thumb reach. |
| AMOLED panel | Offer a **pure-black dark theme** (`#000000`) — real battery savings + great contrast. Default to follow system theme. |
| Punch-hole + curved corners + gesture bar | Wrap screen content in **`SafeArea`** so nothing hides under the camera/nav. |
| 120Hz | Animated transitions are smooth — use them freely. |
| Touch input | Minimum **48 dp** touch targets, comfortable spacing. |

Implementation notes:
- Set `page.adaptive = True` so controls take the native Android (Material) look.
- Use responsive containers (e.g. `ft.ResponsiveRow`, `expand=True`) instead of fixed widths.
- Provide a light/dark theme toggle; persist the choice in `settings`.

## 5c. Admin / Debug Console

A terminal-style screen inside the app that shows the technical logs you'd normally see
in a terminal — invaluable on the phone, where there is **no console/stdout to watch**.

> This is separate from the user-facing *audit logs* (`transactions`, `account_log`).
> The admin console shows **application/debug events**, not spending history.

### What it shows
- Live, auto-scrolling stream of log lines, **monospace on a dark background**.
- Each line: `HH:MM:SS  LEVEL  module: message`, colored by level
  (DEBUG = grey, INFO = white/green, WARN = amber, ERROR = red).
- Controls: **filter by level**, **pause/resume autoscroll**, **clear**, **copy**,
  **export to file** (reuses the export module).

### Logging architecture
All app code logs through Python's standard `logging` module. A central setup attaches
**three handlers**:

1. **StreamHandler** -> stdout (so `flet run` on desktop still prints to the real terminal).
2. **In-app handler** -> pushes records into an in-memory **ring buffer** (e.g. last 1000
   lines) that the Admin Console renders and live-updates.
3. **RotatingFileHandler** -> a capped log file in app storage (e.g. `logs/app.log`,
   ~1 MB x 3), so logs survive restarts and can be exported.

```
app code ──logging──> root logger ──┬─> StreamHandler (stdout, desktop dev)
                                     ├─> InAppHandler  (ring buffer -> Admin Console UI)
                                     └─> RotatingFileHandler (logs/app.log)
```

### Settings / access
- `settings.log_level` controls verbosity (default INFO; switch to DEBUG when diagnosing).
- Access the console from the Dashboard or tucked under Settings (it is a "power user"
  screen, not part of daily expense tracking).

## 6. Phase 2 — AI assistant (deferred)

Recorded for later; **not** in v1.

Recommended **hybrid** approach when built:
1. Parse the question into a structured query (intent + date range + category + account).
2. The **database computes the number** (never the model — avoids hallucinated totals).
3. An optional small model phrases the reply.

Candidate on-device models (GGUF, run via `llama.cpp` / `llama-cpp-python`, from HuggingFace):

| Model                    | Size (Q4) | Phone fit        |
|--------------------------|-----------|------------------|
| Qwen2.5-1.5B-Instruct    | ~1.0 GB   | Best balance     |
| Llama-3.2-1B-Instruct    | ~0.8 GB   | Lightest         |
| Gemma-2-2B-it            | ~1.5 GB   | Mid/high-end     |

Suggested path: start with a **rule-based query parser** (fast, fully offline, exact),
add an LLM later only if natural-language flexibility is needed.

---

## 7. Suggested build order (v1)

1. Project skeleton + SQLite schema + DB helper layer.
2. Accounts: list / add / rename / adjust balance / archive (+ `account_log`).
3. Add Expense form (incl. image attach) + balance deduction + daily-limit warning.
4. Logs screen with filters (date / category / account).
5. Dashboard: day / month / year aggregates + charts.
6. Export module (CSV, Excel, JSON, HTML, PDF).
7. Admin console + central logging setup (can land early — useful while building).
8. Polish, then `flet build apk` and test on phone.
