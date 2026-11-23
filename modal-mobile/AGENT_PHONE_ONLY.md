# AGENT TASK: set up phone-only Modal dev box (Linux machine, one-time)

You are an agent running on a LINUX machine with this repo checked out.
Goal: after you finish, the user controls everything from their Android phone
(T3 app + modal.com in phone browser). No laptop needed day-to-day.
State (code + pi login + t3 pairing) must survive ON/OFF.

Target files: `modal-mobile/mobile_dev.py` (app `mobile-dev`, volume `mobile-code`),
`modal-mobile/requirements.txt` (`modal>=1.0`). Do not install anything outside the venv.

## Phase 1 — environment (venv only)

1. `cd` to repo root (folder containing `modal-mobile/`).
2. `python3 -m venv venv`
3. `source venv/bin/activate`
4. `pip install -r modal-mobile/requirements.txt`
5. `modal --version` — must succeed.
6. `python3 -m py_compile modal-mobile/mobile_dev.py` — must pass with no output.

## Phase 2 — Modal auth (one time)

1. Run `modal setup`, ask the user to complete the browser login (workspace e.g. `iswarpatel1988`).
2. Verify: `modal profile list` and `modal volume list` both succeed.
3. Confirm `~/.modal.toml` exists. Never commit it.

## Phase 3 — deploy + first boot (this is what enables phone ON/OFF)

1. Deploy (creates the phone-runnable entry):
   `modal deploy modal-mobile/mobile_dev.py`
   Record the dashboard URL it prints (`https://modal.com/apps/<workspace>/...`).
2. First boot, detached so it outlives this machine:
   `modal run modal-mobile/mobile_dev.py::server --detach`
3. Find the container: `modal container list` (note the container ID for `mobile-dev`).
4. Open a shell into THAT container (not a fresh one):
   `modal shell <container-id>`
   (If `modal shell --app mobile-dev` opens a fresh container instead of joining the running box, always use the container ID.)

## Phase 4 — inside the box (in modal shell, as root)

1. `cd /code && ls -la`
2. First time only: `git clone <ASK USER FOR REPO URL> .`
   If `/code` already has files, skip clone and run `git status`.
3. Sanity: `node --version` (want v22), `pi --help | head -n 5`, `export PATH="$HOME/.local/bin:$PATH"; t3 --version`.
4. Confirm persistence symlinks exist: `ls -la ~/.pi ~/.config /code/.box-state/`.
   (Boot script in `mobile_dev.py` creates them; if missing, report the boot log.)
5. Log in pi (interactive — user helps with browser/device code):
   run `pi`, type `/login`, pick provider, complete flow, then quit and run `pi --help` once to confirm.
6. Pair T3 (interactive, once):
   `export PATH="$HOME/.local/bin:$PATH"; t3 up --connect`
   Open the sign-in URL it prints, sign in with the user's T3 account, authorize the host.
   LEAVE this running for the test in Phase 5. (Future boots auto-start `t3 up`; log at `/code/.box-state/t3.log`.)
7. `exit` the shell (leave `modal run --detach` box running).

## Phase 5 — phone handoff test (do WITH the user)

1. Android: install **T3 Code** (Play Store, `com.t3tools.t3code`), sign in with the SAME T3 account from Phase 4.
2. T3 app → Settings → Environments → select the Modal host. Approve device code if asked.
   Web fallback: `app.t3.codes` (same account).
3. In the phone terminal: `cd /code && ls`, `pi --help` — both must work.
4. Prove persistence: create `/code/.phone-test-<date>` from the phone, then in Linux run
   `modal run modal-mobile/mobile_dev.py::exec --help` or re-enter shell and `ls /code` — file must be there.
   (Or stop/start the box and re-check.) Then delete the test file.
5. Prove phone ON/OFF:
   - OFF: phone browser → modal.com → app `mobile-dev` → Stop the `server` run.
   - ON: same page → Run (function `server`) → wait 1–2 min → T3 app reconnects WITHOUT any Linux command,
     `pi` still logged in, `/code` intact.
   - If Run-from-dashboard is unavailable, fallback OFF/ON is `modal app stop mobile-dev` / rerun `--detach`.

## Phase 6 — report back

Tell the user, short and exact:
- Dashboard URL of the deployed app, T3 account used, repo cloned, `pi` provider logged in.
- Phone daily use (3 lines): modal.com Run → T3 app Environments → code; modal.com Stop when done.
- Costs: billed per-second while running, up to 24h per run; Stop when done; `git push` often.
- Anything skipped (e.g. user must paste repo URL, finish `/login` on phone).

## Troubleshooting for the agent

- `t3: command not found` → `export PATH="$HOME/.local/bin:$PATH"`.
- `modal shell --app` gives a fresh empty box → use `modal shell <container-id>` from `modal container list`.
- `pi` asks to log in again after restart → check `ls /code/.box-state/` and `ls -la ~/`; symlinks must point there. If the box was started from an old image before the persist patch, `modal deploy` again and reboot.
- Android sees no host → same T3 account both sides? `t3 up` process alive? `tail /code/.box-state/t3.log`. Use a fresh pairing link per device. Never type `127.0.0.1` on the phone.
- Box dies after 24h → expected; phone hits Run again. Code + logins persist on the volume.
