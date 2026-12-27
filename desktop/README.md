# Aiden desktop + top-bar harness

Two local faces for Aiden, one token rule: **the `NGI_enable` value
never leaves ssh-us.** It lives in `~/.bashrc` there, and everything
below talks to NVIDIA through `aiden_nvidia.py` running on ssh-us.

## Pieces

| Piece | Lives | Role |
|---|---|---|
| `aiden_nvidia.py` | ssh-us `~/.tools/aiden/` | Reads `NGI_enable` from env, else parses the `~/.bashrc` assignment (`.bashrc` early-returns in non-interactive shells). Modes: `status`, `probe`, `chat` (JSON in/out). |
| `aiden-chat` | this machine `~/.local/bin/` | Dedicated GTK3 desktop app window. Sends chat payloads to the helper over the `ssh-us` shell function; only answer text comes back. `--probe` verifies the whole path headlessly. |
| `aiden@acreetionos` applet | this machine, Cinnamon top panel | Dropdown harness: token presence, configured model, open-app / refresh / ping actions. Async subprocess calls so the panel never freezes. |
| `aiden.desktop`, `aiden.svg` | app grid + hicolor icon theme | Launcher and icon for the desktop app. |

## Install

```sh
# on ssh-us (next to the token):
scp -P 2400 desktop/aiden_nvidia.py natalie@us.iso.acreetionos.org:~/.tools/aiden/aiden_nvidia.py

# on this machine:
desktop/install.sh
aiden-chat --probe   # -> token present, NVIDIA answers AIDEN-OK
```

If the applet icon does not appear after install, restart the panel
(right-click panel → Troubleshoot → Restart panel). Cinnamon reads
`enabled-applets` at panel start.

## Configuration

On ssh-us, without touching code:

- `AIDEN_NVIDIA_MODEL` — default `nvidia/nemotron-3.5-lightning-30b-a3b`
  (verified answering on this key; the free catalog lists models this
  account is not entitled to — those 404, and the helper says so).
- `AIDEN_NVIDIA_URL` — default the native Build/Inference endpoint.

Model budgets: reasoning models return empty content at tiny
`max_tokens`; the helper defaults to 2048 and falls back to
`reasoning_content` only when `content` is empty.

## Honest failure behaviour

If NVIDIA is down (the vision tool currently gets
`503 content safety screening is temporarily unavailable` on image
payloads), the dropdown and the app show the upstream error verbatim.
Nothing pretends an answer happened.
