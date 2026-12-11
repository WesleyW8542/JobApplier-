"""Sandboxed execution of a user's locally installed AI CLI (Claude Code, Codex).

Rules (docs/AI_PROVIDERS.md):
* The CLI runs in a fresh, empty temporary directory: no repository, uploads or secrets.
* The environment is an allowlist. API keys are removed so a CLI signed in with the user's
  subscription never silently switches to pay-per-use billing, and app secrets
  (DATABASE_URL, SECRETS_KEY, ...) never reach the child process.
* The prompt goes over stdin, not argv, so it never appears in process listings.
* Hard timeout (the whole process tree is killed) and a cap on captured output.
* We never read or copy the CLI's own credential files; the CLI owns its login.
"""

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.services.ai.base import ProviderNotInstalledError, ProviderTimeoutError

MAX_OUTPUT_BYTES = 5 * 1024 * 1024

# What a CLI needs to find itself, its config and its login, and nothing else.
_ENV_ALLOWLIST = {
    # all platforms
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "TERM",
    "TMPDIR",
    "TEMP",
    "TMP",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
    "XDG_STATE_HOME",
    "SHELL",
    "USER",
    "LOGNAME",
    # Windows
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "HOMEDRIVE",
    "HOMEPATH",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
    # the CLIs' own config-location variables (not credentials)
    "CLAUDE_CONFIG_DIR",
    "CODEX_HOME",
    # corporate proxies / custom CAs
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "https_proxy",
    "http_proxy",
    "no_proxy",
    "SSL_CERT_FILE",
    "NODE_EXTRA_CA_CERTS",
}


def sandbox_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    allowed = {name.upper() for name in _ENV_ALLOWLIST}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env.update(extra or {})
    return env


# Official binaries that editor extensions ship, used when the CLI isn't on PATH.
# Paths are relative to the user's home directory; the newest match wins.
_BUNDLED = {
    "claude": [
        ".local/bin/claude",  # the native installer
        "{editor}/extensions/anthropic.claude-code-*/resources/native-binary/claude",
    ],
    "codex": ["{editor}/extensions/openai.chatgpt-*/bin/*/codex"],
}
_EDITORS = (".vscode", ".vscode-insiders", ".cursor", ".windsurf")


def find_bundled(name: str, home: Path | None = None) -> str | None:
    """The newest official ``name`` binary shipped by an installed editor extension."""
    home = home or Path.home()
    suffix = ".exe" if sys.platform == "win32" else ""
    found: list[Path] = []
    for pattern in _BUNDLED.get(name, []):
        editors = _EDITORS if "{editor}" in pattern else ("",)
        for editor in editors:
            glob = pattern.format(editor=editor) + suffix
            found.extend(p for p in home.glob(glob) if p.is_file())
    if not found:
        return None
    return str(max(found, key=lambda p: p.stat().st_mtime))


def resolve_command(configured: str | None, name: str) -> list[str]:
    """argv prefix for the CLI: the configured path, else PATH, else an editor's copy."""
    if configured:
        return [configured]
    found = shutil.which(name) or find_bundled(name)
    if not found:
        raise ProviderNotInstalledError(f"`{name}` was not found on this computer.")
    return [found]


def is_batch_shim(argv0: str) -> bool:
    """npm installs .cmd shims on Windows; cmd.exe re-parses their arguments."""
    return sys.platform == "win32" and Path(argv0).suffix.lower() in (".cmd", ".bat")


@dataclass
class CLIResult:
    returncode: int
    stdout: str
    stderr: str
    workdir: Path


async def run_cli(
    argv: list[str],
    *,
    stdin_text: str,
    timeout: float,
    files: dict[str, str] | None = None,
    read_back: str | None = None,
    env: dict[str, str] | None = None,
) -> tuple[CLIResult, str | None]:
    """Run ``argv`` in an empty temp dir. ``files`` are written there first; ``read_back``
    names a file to read after the run (e.g. Codex's last-message file)."""
    with tempfile.TemporaryDirectory(prefix="jobapplier-ai-") as tmp:
        workdir = Path(tmp)
        for name, content in (files or {}).items():
            (workdir / name).write_text(content, encoding="utf-8")
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                cwd=workdir,
                env=env if env is not None else sandbox_env(),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise ProviderNotInstalledError(f"`{argv[0]}` could not be started.") from exc
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(stdin_text.encode("utf-8")), timeout=timeout
            )
        except TimeoutError as exc:
            _kill_tree(proc)
            await proc.wait()
            raise ProviderTimeoutError(f"The CLI did not finish within {timeout:.0f}s.") from exc
        extra = None
        if read_back and (workdir / read_back).exists():
            extra = (workdir / read_back).read_text(encoding="utf-8", errors="replace")
        result = CLIResult(
            returncode=proc.returncode if proc.returncode is not None else -1,
            stdout=out[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace"),
            stderr=err[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace"),
            workdir=workdir,
        )
        return result, extra


def _kill_tree(proc: asyncio.subprocess.Process) -> None:
    if sys.platform == "win32":
        # Kill node children of the .cmd shim too.
        taskkill = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "taskkill.exe"
        subprocess.run(  # noqa: S603 - fixed argv, pid is an int
            [str(taskkill), "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False
        )
    else:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
