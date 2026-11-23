# Code from mobile: Modal sandbox + pi + T3

Cloud dev box you control from your phone. Laptop can stay off.

- **Modal sandbox** = always-on Linux box in the cloud (your code + tools live there)
- **pi** (`@earendil-works/pi-coding-agent`) = terminal coding agent (supports `/login` for Claude/OpenAI/etc.)
- **T3** (`t3.codes`) = phone app (iOS/Android) + web (`app.t3.codes`) that drives agents on the box. T3 already supports **Pi** as a provider.

How it connects: the sandbox runs `t3 up` which dials **out** to T3 Connect (relay). No open ports / firewall needed — perfect for an ephemeral Modal box.

## What I need from you (3 things, ~10 min)

1. **Modal account + token** — sign up at modal.com, then on this machine:
   ```
   pip install modal
   modal setup
   ```
   Paste the token it asks for. (I can't do this for you — it's your account.)
   No `~/.modal.toml` found on this machine yet, so this step is still pending.

2. **AI provider login for pi** — inside the sandbox shell run `pi` then `/login`.
   Bring whichever you pay for: Claude (Pro/Max/API), OpenAI, etc. T3 does not resell tokens — it drives your existing login.

3. **T3 account** — install T3 app on your phone:
   - iOS: https://apps.apple.com/us/app/t3-code-remote-claude-more/id6787819824
   - Android: https://play.google.com/store/apps/details?id=com.t3tools.t3code
   Inside the sandbox run `t3 up`, sign in with the same account as the phone, enable **T3 Connect**. Phone then lists the box.

Optional but recommended:
- A GitHub repo URL to clone into `/code` (else I scaffold an empty folder).
- Tailscale as fallback if you prefer LAN-style pairing over T3 Connect relay.
- `MODAL_TIMEOUT` choice: sandboxes bill per-second; default here is 24h max, then re-run. Say if you want auto-shutdown after idle.

## Run it

```bash
pip install modal
modal setup
modal run modal-mobile/mobile_dev.py::server
# in a second terminal:
modal shell   # then: cd /code, git clone ..., pi, t3 up
```

First boot builds the image (~2–4 min: node + pi + t3). Code persists on Modal Volume `mobile-code` at `/code` across restarts.

Costs: Modal bills per-second while the box is up + small volume fee. Terminate with Ctrl-C / `sandbox.terminate()` when done.

## Files

- `mobile_dev.py` — image (node, pi, t3, git) + `server()` long-lived function + volume
- `requirements.txt` — `modal>=1.0`

If you paste Modal docs or hit an error from `modal setup`, send me the output and I'll fix the config.
