# Mobile dev box on Linux — Modal + pi + T3 + Android (redo guide)

`modal shell` doesn't work on Windows, so do this whole flow on Linux.
Architecture: the Modal box dials OUT via `t3 up` (T3 Connect relay).
No inbound ports / firewall rules needed. Code persists on Modal Volume `mobile-code` at `/code`.

---

## 0. On Linux — prerequisites

```bash
# Node 22+ (apt's nodejs is too old for pi/t3 — use nodesource or fnm)
node --version  # want v22+

# Python 3.10+ with venv
python3 --version
```

Copy this repo (or at least `modal-mobile/`) to the Linux machine.

---

## 1. Create venv + install modal (inside venv only)

```bash
cd /path/to/ecomtest

python3 -m venv venv
source venv/bin/activate

pip install -r modal-mobile/requirements.txt
# (or: pip install "modal>=1.0")

modal --version
```

## 2. Auth with Modal (one time)

```bash
source venv/bin/activate
modal setup
```

- Browser opens → log in → workspace (e.g. `iswarpatel1988`).
- Verifies with:
```bash
modal profile list
modal volume list
```
- Token lands at `~/.modal.toml`. Keep it — don't commit it.

## 3. Start the persistent box

```bash
source venv/bin/activate
modal run modal-mobile/mobile_dev.py::server
```

First run builds the image (Node 22 + pi + t3 + git). Takes a few minutes once, cached after.
Leave this terminal running — it holds the box alive (up to 24h per run). Note the run URL, e.g.
`https://modal.com/apps/<workspace>/main/<run-id>`.

The box prints:

```
=== mobile-dev box up ===
Volume mounted at /code (persists across runs).
```

## 4. Shell into the box (second terminal — works on Linux)

```bash
source venv/bin/activate
modal shell --app mobile-dev
```

You land as root inside the container. Then:

```bash
cd /code
ls -la

# first time only — clone your repo INTO /code
git clone <your-repo-url> .
# e.g. git clone https://github.com/you/myapp.git .

# sanity
node --version   # v22.x
pi --help | head -n 5
t3 --version     # v0.1.x (if not on PATH: export PATH="$HOME/.local/bin:$PATH")
```

## 5. Log in pi (inside modal shell)

```bash
pi
# then type: /login
# pick your provider (Claude Pro/Max, OpenAI, etc.) and finish the browser/device flow
```

Verify: ask pi something small, or run `pi --help`. Leave it logged in — auth persists on the Volume for that container run; re-login if you get a fresh container and it prompts.

Tip: do heavy auth (Claude login) in this shell where copy-paste is easy, not from the phone.

## 6. Bring the box online for your phone

Inside the same modal shell:

```bash
export PATH="$HOME/.local/bin:$PATH"
t3 up
# or: t3 up --connect
```

- First run: it prints a sign-in URL / device code — open it on your laptop, sign in with your T3 account, authorize the host.
- Keep `t3 up` running in that shell (it is the relay). Don't Ctrl-C it.

## 7. Pair T3 Android app

1. On Android: install **T3 Code** from Google Play (`com.t3tools.t3code`).
2. Open the app → **sign in with the SAME T3 account** you used for `t3 up`.
3. Go to **Settings → Environments** — your Modal box (`mobile-dev` host) appears via T3 Connect.
4. Select it. If it asks for approval, confirm the matching device code on the host terminal or an already-connected device.
5. You should land in `/code` with terminal + file browser + diff view.

Alternative (LAN/QR, same-network only — usually NOT needed for Modal, use Connect instead):
```bash
t3 pair
# scan QR or paste pairing URL into Android's Add environment screen
```
Do NOT use `127.0.0.1` from Android — that points at the phone, not the box. Use T3 Connect.

Web fallback: `https://app.t3.codes/` signed into the same account also shows the host.

## 8. Code from your phone (daily use)

- `modal run …::server` running on Linux + `t3 up` running inside shell + Android app signed in.
- Drive `pi` from phone terminal: start runs, approve steps, browse files/diffs, commit/push.
- Push often (`git push`) — Volume persists, but git is your real backup.

## 9. Shutdown / resume

- Stop: Ctrl-C the `t3 up` shell, `exit` the modal shell, then Ctrl-C the `modal run` terminal (or Stop the run at modal.com).
- Resume: repeat steps 3 → 4 → `t3 up`. `/code` contents persist via the `mobile-code` Volume.
- Costs: billed per-second while the box is up. Stop it when done coding.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `t3: command not found` | `export PATH="$HOME/.local/bin:$PATH"` then `t3 --version` |
| `pi` asks to login again | Re-run `pi` → `/login` (fresh container loses session) |
| Android doesn't see host | Same T3 account on both sides? `t3 up` still running? Use `t3 up --connect`, fresh pairing link per device |
| Box idle/killed after 24h | Re-run `modal run …::server` |
| Auth lost on Linux | `modal setup` again, check `~/.modal.toml` exists |

Files: `modal-mobile/mobile_dev.py` (app `mobile-dev`, volume `mobile-code`), `modal-mobile/requirements.txt` (`modal>=1.0`).
