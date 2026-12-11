"""Start the official sign-in of the user's Claude Code or Codex CLI (D36).

"Log in" in the app runs the CLI's own login command (`claude auth login --claudeai`,
`codex login`). The CLI opens Anthropic's or OpenAI's sign-in page in the browser and
stores its own credentials. JobApplier never sees a password, token or cookie: the
process's output isn't read, and credentials files are never opened. Only on the user's
own computer (never hosted), one sign-in at a time per CLI, killed after 10 minutes.
"""

import os
import subprocess
import sys
import tempfile
import threading

from app.services.ai.base import ProviderKind
from app.services.ai.providers.cli import resolve_command, sandbox_env

LOGIN_ARGS = {
    ProviderKind.CLAUDE_CODE: ("claude", ["auth", "login", "--claudeai"]),
    ProviderKind.CODEX: ("codex", ["login"]),
}
TIMEOUT_SECONDS = 600
# What a sign-in needs to open the browser on Linux desktops (not credentials).
_DESKTOP_ENV = ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR")

_running: dict[ProviderKind, subprocess.Popen] = {}
_lock = threading.Lock()


def supports_login(kind: ProviderKind) -> bool:
    return kind in LOGIN_ARGS


def start_login(kind: ProviderKind, executable: str | None) -> bool:
    """Open the CLI's sign-in. False if one is already in progress for this CLI."""
    name, args = LOGIN_ARGS[kind]
    argv = [*resolve_command(executable, name), *args]
    with _lock:
        current = _running.get(kind)
        if current is not None and current.poll() is None:
            return False
        options: dict = {
            "cwd": tempfile.gettempdir(),
            # Allowlisted environment: API keys are removed, so a subscription sign-in
            # can't silently turn into pay-per-use billing.
            "env": sandbox_env({k: os.environ[k] for k in _DESKTOP_ENV if k in os.environ}),
        }
        if sys.platform == "win32":
            # Its own console window, so any prompt the CLI shows is visible to the user.
            options["creationflags"] = subprocess.CREATE_NEW_CONSOLE
        else:
            options.update(
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        process = subprocess.Popen(argv, **options)  # noqa: S603 - fixed argv, no shell
        _running[kind] = process
    timer = threading.Timer(TIMEOUT_SECONDS, _stop, args=(process,))
    timer.daemon = True
    timer.start()
    return True


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.kill()
