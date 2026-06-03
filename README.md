# parking-mgmt

A small Python job that sends a single POST request (with a fixed JSON body) to
an external parking API and saves the raw response to a date-stamped local file.
The call is judged successful purely by its HTTP status. It is designed to run
unattended on a Windows machine every weekday (Mon–Fri) via **Windows Task
Scheduler**.

> **Note:** the POST *creates a parking session* on the remote side — it is a
> state-changing call, not a read. It runs **once per weekday**: a second call
> the same day returns `400` ("session already started"), which is treated as
> success ("already submitted"), not an error. It is never retried automatically
> (a retry could submit a duplicate), and `--dry-run` does not send it at all.

## How it works

```
Task Scheduler (Mon–Fri)
        │
        ▼
scripts/run_sync.ps1  ──►  .venv\Scripts\python.exe -m parking_sync
                                       │
   ┌──────────┬──────────────┬─────────┼──────────────┬──────────────┐
   ▼          ▼              ▼         ▼              ▼              ▼
config     token.json   payload.json api_client   classify       storage
(.env)     (JWT)        (POST body)  (auth)        status         (raw response)
                                       │              │              │
                                       └──► POST ──► response ───────┘
                                                      │
                              2xx -> save │ dup 400 -> "already submitted" │ else -> error
                                                      ▼
                                     data\parking-YYYY-MM-DD.<ext>
```

The saved file's extension is chosen from the response `Content-Type`
(`.json` by default). Re-running a given date overwrites that day's file.

## Setup (run once on the target machine)

Requires Python 3.10+ (`py` launcher recommended).

```powershell
# 1. Create the venv and install dependencies (add -Dev for test deps)
.\scripts\setup.ps1

# 2. Edit the generated .env and payload.json with your real values
notepad .env
notepad payload.json

# 3. Set PARKING_AUTH_* in .env, then obtain the auth token (see "Authentication")
.\scripts\login.ps1
```

`setup.ps1` creates two git-ignored, user-specific files from committed
templates: `.env` from [`.env.example`](.env.example) (URL, endpoint, and every
setting/default) and `payload.json` from
[`payload.example.json`](payload.example.json) (the JSON body sent with the
POST; path configurable via `PARKING_REQUEST_BODY_FILE`). The auth token
(`token.json`) is **not** templated — see below.

## Authentication

The API is authenticated with a **bearer JWT** that you obtain by logging in to
PMC (mobile number + 6-digit SMS code). The token is stored in a git-ignored
`token.json` — kept separate from `.env` so refreshing it never touches the
static config:

```json
{ "authToken": "<your-JWT>" }
```

Only `authToken` is read. The token has a **~3-month lifetime and no refresh
token**, so it must be re-obtained by logging in again when it expires. The
daily job reads the JWT's `exp` claim and will:

- **warn** in the logs when the token is within 7 days of expiry, and
- **fail fast** (exit 1, clear message) once it has expired — instead of a
  cryptic `401` mid-run.

### Refreshing the token (login)

Set `PARKING_AUTH_URL` and `PARKING_AUTH_PHONE` in `.env`, then run:

```powershell
.\scripts\login.ps1
```

This sends an SMS code to your phone, prompts you for the 6-digit code, exchanges
it for a fresh JWT (via PMC's `sendCustomerOTP` / `verifyCustomerOTP`), and
writes `token.json`. Do it whenever the daily job warns the token is expiring
(roughly quarterly). If you capture the code another way you can skip the prompt:
`.\scripts\login.ps1 -Otp 123456`.

### Hands-off refresh via Telegram

Instead of typing the code at a terminal, a Telegram bot can DM you for it — so
the daily job can refresh the token on its own when it expires. The SMS still
goes to your phone; you just reply to the bot with the 6 digits.

**One-time setup:**

1. In Telegram, message **@BotFather**, run `/newbot`, and copy the bot token
   into `.env` as `PARKING_TELEGRAM_BOT_TOKEN`.
2. Open your new bot and send it any message (so it can DM you back).
3. Run `.\scripts\telegram_chat_id.ps1` and copy the printed id into `.env` as
   `PARKING_TELEGRAM_CHAT_ID`.
4. Set `PARKING_AUTO_REFRESH=true` to let the daily job refresh automatically.

**How it behaves:**

- **Proactively:** within 7 days of expiry the daily job DMs you a heads-up.
- **On expiry:** with `PARKING_AUTO_REFRESH=true`, the daily job triggers the
  OTP, DMs you for the code, waits up to `PARKING_OTP_TIMEOUT` seconds (default
  300) for your reply, refreshes `token.json`, and continues that day's POST.
  Reply promptly — the SMS code is short-lived. If it times out, the run exits 1
  and you can re-run it (or use `.\scripts\login.ps1 -Telegram` on demand).

> Auto-refresh fires at the scheduled run time, so reply when you get the DM. The
> 7-day heads-up means you can refresh in advance and rarely get pinged at 6:30am.
> A dry run never triggers a refresh or an SMS.

## Run manually

```powershell
.\scripts\run_sync.ps1               # send the POST, save the response into data\
.\scripts\run_sync.ps1 -DryRun       # log what would be sent; send nothing
.\scripts\run_sync.ps1 -VerboseLog   # DEBUG-level logging
```

Or directly:

```powershell
.\.venv\Scripts\python.exe -m parking_sync --dry-run --verbose
.\.venv\Scripts\python.exe -m parking_sync --date 2026-06-02   # override the date stamp
```

## Schedule it (Mon–Fri)

```powershell
.\scripts\register_task.ps1 -Time "06:30"
# Runs only while you're logged in. To run regardless of login (prompts for password):
.\scripts\register_task.ps1 -Time "06:30" -RunWhenLoggedOff
```

Test, inspect, or remove the task:

```powershell
Start-ScheduledTask  -TaskName "ParkingSync"
Get-ScheduledTask    -TaskName "ParkingSync"
Unregister-ScheduledTask -TaskName "ParkingSync" -Confirm:$false
```

## Tests

```powershell
.\scripts\setup.ps1 -Dev
.\.venv\Scripts\python.exe -m pytest
```

## Output & logs

- Data: `data\parking-YYYY-MM-DD.<ext>` — the raw response body (extension from
  the response `Content-Type`, `.json` by default; atomic writes, re-running a
  date overwrites it).
- Logs: `logs\parking_sync.log` (rotating). Both directories are git-ignored.

Exit codes:

- `0` — success, or the session was already submitted today (`400`).
- `1` — configuration error: bad/missing `.env`, `payload.json`, or `token.json`,
  or an **expired** auth token.
- `2` — request/runtime error: network failure or an unexpected non-2xx status.
