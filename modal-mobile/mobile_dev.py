"""Modal mobile dev box: cloud machine running pi + t3 for phone-only coding.

GOAL: after one-time Linux setup, the phone alone can turn the box
ON/OFF with state preserved. No laptop needed day-to-day.

How it works:
- Code lives on Volume `mobile-code` at /code (persists across runs).
- Auth/config (~/.pi, ~/.config, ~/.t3, ~/.local/share, ~/.cache)
  is redirected into /code/.box-state/ via symlinks on every boot,
  so `pi /login` and `t3` pairing survive restarts. Login ONCE.
- Box dials OUT via `t3 up` (T3 Connect relay). No inbound ports.
- Day-to-day ON/OFF is done from the phone browser at modal.com
  (Run / Stop the deployed `server` function) + T3 Android app.
  Detached runs keep going even after the Linux machine is off.

Linux one-time setup (agent does this):
    modal deploy modal-mobile/mobile_dev.py
    modal run modal-mobile/mobile_dev.py::server --detach   # first boot
    modal shell --app mobile-dev   # or: modal shell <container-id from modal container list>
    # inside: clone repo, pi (/login), t3 up --connect (login once)

Phone daily use:
    ON:  phone browser -> modal.com -> app `mobile-dev` -> function `server` -> Run
    WAIT ~1-2 min, then T3 Android app (same T3 account) -> Environments -> host
    OFF: modal.com -> Stop (or let 24h timeout kill it). /code + logins persist.
"""
import modal
import os
import subprocess
import time

app = modal.App("mobile-dev")

volume = modal.Volume.from_name("mobile-code", create_if_missing=True)

STATE_DIR = "/code/.box-state"

# Dot-paths that hold logins / pairing. Everything is moved under
# STATE_DIR on first boot, then symlinked back, so restarts keep auth.
PERSIST = [
    ".pi",
    ".config",
    ".t3",
    ".local/share/t3",
    ".cache/t3",
]

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git", "curl", "ca-certificates", "openssh-client", "gnupg")
    # Node 22 via nodesource (apt's nodejs is too old for pi/t3)
    .run_commands(
        "curl -fsSL https://deb.nodesource.com/setup_22.x | bash -",
        "apt-get install -y nodejs",
        "node --version && npm --version",
        "npm install -g --ignore-scripts @earendil-works/pi-coding-agent",
        "curl -fsSL https://t3.codes/install.sh | sh || npm install -g t3@latest",
        "ls ~/.local/bin/t3 /usr/local/bin/t3 2>/dev/null; t3 --version || ~/.local/bin/t3 --version || echo 't3 installed (check PATH)'",
        "pi --help 2>&1 | head -n 5 || echo 'pi installed'",
    )
    .env({"SHELL": "/bin/bash", "PATH": "/root/.local/bin:/usr/local/bin:/usr/bin:/bin"})
)


def _persist_home():
    """Move $HOME dot-paths into /code/.box-state and symlink them back."""
    home = os.path.expanduser("~")
    os.makedirs(STATE_DIR, exist_ok=True)
    for rel in PERSIST:
        src = os.path.join(home, rel)  # e.g. /root/.pi
        parent = os.path.dirname(rel)
        dst_parent = os.path.join(STATE_DIR, parent)
        os.makedirs(dst_parent, exist_ok=True)
        dst = os.path.join(STATE_DIR, rel.replace("/", "__"))
        try:
            if os.path.islink(src):
                continue  # already linked from a previous boot
            if os.path.exists(src) and not os.path.exists(dst):
                os.rename(src, dst)
            elif not os.path.exists(dst):
                os.makedirs(dst, exist_ok=True)
            if os.path.exists(src) and not os.path.islink(src):
                import shutil
                shutil.rmtree(src, ignore_errors=True)
            parent_dir = os.path.dirname(src)
            os.makedirs(parent_dir, exist_ok=True)
            if not os.path.lexists(src):
                os.symlink(dst, src)
            print(f"persist: {src} -> {dst}")
        except Exception as e:
            print(f"persist skipped {rel}: {e}")


def _maybe_start_t3():
    """Auto-start `t3 up` in background if already paired, else print login hint."""
    log = os.path.join(STATE_DIR, "t3.log")
    os.makedirs(STATE_DIR, exist_ok=True)
    # If a previous pairing exists under state, t3 up won't need interaction.
    try:
        p = subprocess.Popen(
            ["bash", "-lc", f"export PATH=\"$HOME/.local/bin:$PATH\"; t3 up --connect >>{log} 2>&1"],
        )
        print(f"t3 auto-start attempted (pid {p.pid}), log: {log}")
        print("If this is the FIRST boot, open the shell and run `t3 up` interactively to sign in.")
    except Exception as e:
        print(f"t3 auto-start failed (run `t3 up` manually in modal shell): {e}")


@app.function(
    image=image,
    volumes={"/code": volume},
    timeout=24 * 3600,  # one deployment runs up to 24h; phone hits Run again for next session
)
def server():
    """Long-lived box. Deploy once, Run/Stop from phone browser."""
    _persist_home()
    volume.commit()
    print("=== mobile-dev box up ===")
    print("Volume: /code persists. Auth symlinked from /code/.box-state (pi/t3 logins survive).")
    print("")
    print("FIRST BOOT (Linux shell): modal shell --app mobile-dev")
    print("  cd /code && git clone <repo> . ; pi  -> /login ; t3 up --connect")
    print("DAILY PHONE USE: modal.com Run server -> wait -> T3 Android app -> Environments.")
    print("STOP: modal.com Stop. State stays on the volume.")
    _maybe_start_t3()
    while True:
        time.sleep(60)
        try:
            volume.commit()
        except Exception:
            pass
