#!/usr/bin/env python3
"""Herdr agent picker ordered by the latest meaningful activity."""

from __future__ import annotations

import fcntl
import json
import os
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from collections.abc import Callable, Iterator
from typing import Any, Iterable
from urllib import error as urllib_error
from urllib import request as urllib_request


PLUGIN_ID = "ugurtarlig.agent-recency"
STATE_FILENAME = "activity.json"
ERROR_LOG_FILENAME = "errors.log"
FZF_FALLBACK_PATHS = (
    Path("/opt/homebrew/bin/fzf"),
    Path("/usr/local/bin/fzf"),
    Path("/opt/local/bin/fzf"),
    Path.home() / ".local" / "bin" / "fzf",
    Path.home() / ".nix-profile" / "bin" / "fzf",
)
ADAPTIVE_FZF_COLORS = (
    "bg:-1,bg+:-1,gutter:-1,fg:-1,fg+:-1:underline,"
    "hl:green,hl+:green:bold:underline,pointer:magenta:bold,"
    "prompt:cyan,header:blue,info:yellow,border:bright-black"
)
ANSI_RESET = "\x1b[0m"
STATUS_COLORS = {
    "blocked": "\x1b[31m",
    "working": "\x1b[33m",
    "done": "\x1b[36m",
    "idle": "\x1b[32m",
    "unknown": "\x1b[90m",
}
SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")


def herdr_bin() -> str:
    return os.environ.get("HERDR_BIN_PATH", "herdr")


def resolve_fzf() -> str | None:
    """Find fzf even when a GUI-launched Herdr server has a minimal PATH."""
    candidates = [
        os.environ.get("FZF_BIN"),
        shutil.which("fzf"),
        *(str(path) for path in FZF_FALLBACK_PATHS),
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def run_herdr(args: list[str], *, capture: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [herdr_bin(), *args],
        check=False,
        text=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )


def herdr_result(args: list[str]) -> dict[str, Any]:
    result = run_herdr(args)
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "Herdr command failed").strip()
        raise RuntimeError(message)
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Herdr returned invalid JSON: {error}") from error
    value = payload.get("result", payload)
    if not isinstance(value, dict):
        raise RuntimeError("Herdr returned an unexpected response")
    return value


def state_dir() -> Path:
    configured = os.environ.get("HERDR_PLUGIN_STATE_DIR")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".config" / "herdr" / "plugin-state" / PLUGIN_ID


def log_error(message: str) -> None:
    """Keep detached focus and picker failures diagnosable."""
    directory = state_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        with (directory / ERROR_LOG_FILENAME).open("a", encoding="utf-8") as log:
            log.write(f"{timestamp} {message.rstrip()}\n")
    except OSError:
        # Error reporting must never replace the original failure.
        pass


def load_state(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {"panes": {}}
    if not isinstance(value, dict) or not isinstance(value.get("panes"), dict):
        return {"panes": {}}
    return value


def update_state(mutator: Any) -> None:
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True)
    lock_path = directory / f"{STATE_FILENAME}.lock"
    state_path = directory / STATE_FILENAME

    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state = load_state(state_path)
        mutator(state)
        handle, temporary_name = tempfile.mkstemp(prefix="activity-", suffix=".json", dir=directory)
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as temporary:
                json.dump(state, temporary, indent=2, sort_keys=True)
                temporary.write("\n")
            os.replace(temporary_path, state_path)
        finally:
            temporary_path.unlink(missing_ok=True)


def find_pane_id(value: Any) -> str | None:
    if isinstance(value, dict):
        pane_id = value.get("pane_id")
        if isinstance(pane_id, str) and pane_id:
            return pane_id
        pane = value.get("pane")
        if isinstance(pane, dict):
            nested_id = pane.get("pane_id")
            if isinstance(nested_id, str) and nested_id:
                return nested_id
        for nested in value.values():
            result = find_pane_id(nested)
            if result:
                return result
    elif isinstance(value, list):
        for nested in value:
            result = find_pane_id(nested)
            if result:
                return result
    return None


def record_event() -> int:
    event_name = os.environ.get("HERDR_PLUGIN_EVENT", "unknown")
    try:
        event = json.loads(os.environ.get("HERDR_PLUGIN_EVENT_JSON", "{}"))
    except json.JSONDecodeError:
        return 0
    pane_id = find_pane_id(event)
    if not pane_id:
        return 0

    def mutate(state: dict[str, Any]) -> None:
        panes = state.setdefault("panes", {})
        if event_name == "pane.closed":
            panes.pop(pane_id, None)
            return
        panes[pane_id] = {
            "event": event_name,
            "last_event_unix": time.time(),
        }

    update_state(mutate)
    return 0


def unique_paths(paths: Iterable[Path]) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        key = str(path)
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def reverse_jsonl(path: Path, chunk_size: int = 64 * 1024) -> Iterator[dict[str, Any]]:
    """Yield valid JSON objects from a JSONL file, newest line first."""
    try:
        with path.open("rb") as transcript:
            transcript.seek(0, os.SEEK_END)
            position = transcript.tell()
            remainder = b""

            while position > 0:
                read_size = min(chunk_size, position)
                position -= read_size
                transcript.seek(position)
                remainder = transcript.read(read_size) + remainder
                lines = remainder.split(b"\n")
                remainder = lines[0]

                for line in reversed(lines[1:]):
                    if not line.strip():
                        continue
                    try:
                        value = json.loads(line)
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        continue
                    if isinstance(value, dict):
                        yield value

            if remainder.strip():
                try:
                    value = json.loads(remainder)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    return
                if isinstance(value, dict):
                    yield value
    except OSError:
        return


def timestamp_unix(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def codex_activity_record(record: dict[str, Any]) -> bool:
    return record.get("type") == "response_item" and isinstance(record.get("payload"), dict)


def claude_activity_record(record: dict[str, Any]) -> bool:
    if record.get("type") not in {"user", "assistant"} or record.get("isMeta") is True:
        return False
    message = record.get("message")
    return isinstance(message, dict) and message.get("role") in {"user", "assistant"}


def latest_transcript_activity(
    paths: Iterable[Path], predicate: Callable[[dict[str, Any]], bool]
) -> float | None:
    latest: float | None = None
    for path in paths:
        for record in reverse_jsonl(path):
            if not predicate(record):
                continue
            timestamp = timestamp_unix(record.get("timestamp"))
            if timestamp is not None:
                latest = timestamp if latest is None else max(latest, timestamp)
                break
    return latest


def session_activity(agent: dict[str, Any]) -> float | None:
    session = agent.get("agent_session")
    if not isinstance(session, dict):
        return None
    session_id = session.get("value")
    if not isinstance(session_id, str) or not session_id or "/" in session_id:
        return None

    home = Path.home()
    agent_name = str(session.get("agent") or agent.get("agent") or "").lower()
    source = str(session.get("source") or "").lower()

    if agent_name == "codex" or source.endswith(":codex"):
        codex_home = Path(os.environ.get("CODEX_HOME", home / ".codex")).expanduser()
        candidates = list((codex_home / "sessions").glob(f"*/*/*/*-{session_id}.jsonl"))
        candidates.extend((codex_home / "archived_sessions").glob(f"*-{session_id}.jsonl"))
        return latest_transcript_activity(candidates, codex_activity_record)

    if agent_name == "claude" or source.endswith(":claude"):
        configured = Path(os.environ.get("CLAUDE_CONFIG_DIR", home / ".config" / "claude"))
        roots = unique_paths([configured.expanduser(), home / ".config" / "claude", home / ".claude"])
        candidates: list[Path] = []
        for root in roots:
            candidates.extend((root / "projects").glob(f"*/{session_id}.jsonl"))
        return latest_transcript_activity(candidates, claude_activity_record)

    return None


def event_mtime(pane_id: str, state: dict[str, Any]) -> float | None:
    pane = state.get("panes", {}).get(pane_id, {})
    value = pane.get("last_event_unix") if isinstance(pane, dict) else None
    return float(value) if isinstance(value, (int, float)) else None


def last_activity(agent: dict[str, Any], state: dict[str, Any]) -> float | None:
    transcript_activity = session_activity(agent)
    if transcript_activity is not None:
        return transcript_activity
    return event_mtime(str(agent.get("pane_id", "")), state)


def relative_time(timestamp: float | None, now: float | None = None) -> str:
    if timestamp is None:
        return "—"
    seconds = max(0, int((time.time() if now is None else now) - timestamp))
    if seconds < 5:
        return "now"
    if seconds < 60:
        return f"{seconds}s ago"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    return f"{days}d ago"


def absolute_time(timestamp: float | None) -> str:
    if timestamp is None:
        return "—"
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def status_symbol(status: str, now: float | None = None) -> str:
    """Return the same status glyph family Herdr 0.7.4 uses in its sidebar."""
    normalized = status.lower()
    if normalized == "working":
        instant = time.time() if now is None else now
        return SPINNER_FRAMES[int(instant * 8) % len(SPINNER_FRAMES)]
    return {
        "blocked": "◉",
        "done": "●",
        "idle": "✓",
        "unknown": "○",
    }.get(normalized, "○")


def colorize_status(text: str, status: str) -> str:
    color = STATUS_COLORS.get(status.lower(), STATUS_COLORS["unknown"])
    return f"{color}{text}{ANSI_RESET}"


def visible_agent_row(
    timestamp: float | None,
    status: str,
    agent_name: str,
    workspace: str,
    now: float,
) -> str:
    status_text = colorize_status(f"{status_symbol(status, now)} {status:<8}", status)
    return (
        f"{relative_time(timestamp, now):<12}  "
        f"{absolute_time(timestamp):<19}  "
        f"{status_text}  "
        f"{agent_name:<8}  "
        f"{workspace}"
    )


def render_picker_input(rows: list[dict[str, Any]], now: float) -> str:
    return "\n".join(
        (
            f"{row['pane_id']}\t{row['timestamp'] or 0:.6f}\t"
            f"{visible_agent_row(row['timestamp'], row['status'], row['agent_name'], row['workspace'], now)}"
        )
        for row in rows
    )


def agent_rows() -> list[dict[str, Any]]:
    agents = herdr_result(["agent", "list"]).get("agents", [])
    workspaces = herdr_result(["workspace", "list"]).get("workspaces", [])
    labels = {
        workspace.get("workspace_id"): workspace.get("label") or workspace.get("workspace_id")
        for workspace in workspaces
        if isinstance(workspace, dict)
    }
    state = load_state(state_dir() / STATE_FILENAME)
    now = time.time()
    picker_pane_id = os.environ.get("HERDR_PANE_ID", "")
    rows: list[dict[str, Any]] = []

    for agent in agents:
        if not isinstance(agent, dict):
            continue
        pane_id = str(agent.get("pane_id") or "")
        if pane_id == picker_pane_id or not agent.get("agent"):
            continue
        timestamp = last_activity(agent, state)
        workspace_id = str(agent.get("workspace_id", ""))
        workspace = str(labels.get(workspace_id) or workspace_id or "—")
        status = str(agent.get("agent_status") or "unknown")
        agent_name = str(agent.get("agent") or "unknown")
        visible = visible_agent_row(timestamp, status, agent_name, workspace, now)
        rows.append(
            {
                "pane_id": pane_id,
                "timestamp": timestamp,
                "status": status,
                "agent_name": agent_name,
                "workspace": workspace,
                "visible": visible,
            }
        )

    rows.sort(
        key=lambda row: (
            row["timestamp"] is not None,
            row["timestamp"] if row["timestamp"] is not None else 0,
            row["visible"],
        ),
        reverse=True,
    )
    return rows


def print_rows(rows: list[dict[str, Any]]) -> None:
    print(
        f"{'LAST ACTIVE':<12}  {'TIMESTAMP':<19}  "
        f"{'STATUS':<10}  {'AGENT':<8}  WORKSPACE"
    )
    for row in rows:
        print(row["visible"])


def schedule_focus(target_pane: str) -> None:
    overlay_pane = os.environ.get("HERDR_PANE_ID", "")
    command = [sys.executable, str(Path(__file__).resolve()), "focus", target_pane, overlay_pane]
    subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=os.environ.copy(),
        start_new_session=True,
    )


def fzf_command(fzf: str, header: str, listen_port: int | None = None) -> list[str]:
    command = [
        fzf,
        f"--color={ADAPTIVE_FZF_COLORS}",
        "--ansi",
        "--exact",
        "--delimiter=\\t",
        "--with-nth=3",
        "--no-sort",
        "--layout=reverse",
        "--border=rounded",
        "--info=inline",
        "--prompt=recent agents › ",
        f"--header={header}\nEnter: focus  ·  Esc: close",
        "--header-first",
        "--cycle",
    ]
    if listen_port is not None:
        command.extend(
            [
                f"--listen-unsafe=127.0.0.1:{listen_port}",
                "--track",
            ]
        )
    return command


def fzf_supports_live_reload(fzf: str) -> bool:
    result = subprocess.run(
        [fzf, "--help"],
        check=False,
        text=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0 and "--listen-unsafe" in result.stdout


def reserve_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def animate_picker_rows(
    rows: list[dict[str, Any]],
    rows_path: Path,
    port: int,
    api_key: str,
    stop: threading.Event,
) -> None:
    reload_action = f"reload(cat {shlex.quote(str(rows_path))})".encode()
    endpoint = f"http://127.0.0.1:{port}/"
    refresh_interval = 0.125 if any(row["status"] == "working" for row in rows) else 1.0

    while not stop.wait(refresh_interval):
        try:
            rows_path.write_text(render_picker_input(rows, time.time()), encoding="utf-8")
            request = urllib_request.Request(
                endpoint,
                data=reload_action,
                method="POST",
                headers={"X-API-Key": api_key},
            )
            with urllib_request.urlopen(request, timeout=0.2):
                pass
        except (OSError, urllib_error.URLError):
            # fzf may not have opened its listener yet, or may already be closing.
            continue


def run_picker_ui(fzf: str, header: str, rows: list[dict[str, Any]]) -> tuple[int, str]:
    initial_input = render_picker_input(rows, time.time())
    if not fzf_supports_live_reload(fzf):
        result = subprocess.run(
            fzf_command(fzf, header),
            input=initial_input,
            text=True,
            stdout=subprocess.PIPE,
            check=False,
        )
        return result.returncode, result.stdout

    with tempfile.TemporaryDirectory(prefix="herdr-agent-recency-") as temporary:
        rows_path = Path(temporary) / "rows"
        rows_path.write_text(initial_input, encoding="utf-8")
        port = reserve_local_port()
        api_key = secrets.token_urlsafe(32)
        environment = os.environ.copy()
        environment["FZF_API_KEY"] = api_key

        with rows_path.open("r", encoding="utf-8") as source:
            process = subprocess.Popen(
                fzf_command(fzf, header, listen_port=port),
                stdin=source,
                stdout=subprocess.PIPE,
                text=True,
                env=environment,
            )
        stop = threading.Event()
        animator = threading.Thread(
            target=animate_picker_rows,
            args=(rows, rows_path, port, api_key, stop),
            name="agent-recency-spinner",
            daemon=True,
        )
        animator.start()
        try:
            stdout, _ = process.communicate()
        finally:
            stop.set()
            animator.join(timeout=0.5)
        return process.returncode, stdout


def focus_after_close(target_pane: str, overlay_pane: str = "") -> int:
    time.sleep(0.08)
    if overlay_pane:
        closed = run_herdr(["plugin", "pane", "close", overlay_pane])
        if closed.returncode != 0:
            detail = (closed.stderr or closed.stdout or "Herdr pane close failed").strip()
            log_error(f"could not close overlay {overlay_pane}: {detail}")
    time.sleep(0.08)
    result = run_herdr(["agent", "focus", target_pane])
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "Herdr agent focus failed").strip()
        log_error(f"could not focus {target_pane}: {detail}")
    return result.returncode


def picker() -> int:
    try:
        rows = agent_rows()
    except RuntimeError as error:
        print(f"agent-recency: {error}", file=sys.stderr)
        time.sleep(1.5)
        return 1
    if not rows:
        print("No Herdr agents are currently available.")
        time.sleep(1.0)
        return 0

    fzf = resolve_fzf()
    if not fzf:
        print(
            "agent-recency requires fzf (set FZF_BIN or install it in a standard location).",
            file=sys.stderr,
        )
        time.sleep(1.5)
        return 1

    header = (
        f"{'LAST ACTIVE':<12}  {'TIMESTAMP':<19}  "
        f"{'STATUS':<10}  {'AGENT':<8}  WORKSPACE"
    )
    returncode, stdout = run_picker_ui(fzf, header, rows)
    if returncode in {1, 130}:
        return 0
    if returncode != 0:
        message = f"fzf exited with status {returncode}"
        log_error(message)
        print(f"agent-recency: {message}", file=sys.stderr)
        time.sleep(1.5)
        return returncode
    if not stdout.strip():
        return 0
    target_pane = stdout.split("\t", 1)[0].strip()
    if target_pane:
        schedule_focus(target_pane)
    return 0


def diagnose_startup() -> int:
    """Print the plugin-controlled startup phases without opening fzf."""
    started = time.perf_counter()
    phase = started
    try:
        rows = agent_rows()
    except RuntimeError as error:
        print(f"agent-recency: {error}", file=sys.stderr)
        return 1
    rows_done = time.perf_counter()

    fzf = resolve_fzf()
    fzf_resolved = time.perf_counter()
    live_reload = fzf_supports_live_reload(fzf) if fzf else False
    capability_done = time.perf_counter()

    print(f"agent rows ({len(rows)}): {rows_done - phase:.3f}s")
    print(f"fzf resolution:       {fzf_resolved - rows_done:.3f}s")
    print(f"fzf capability check: {capability_done - fzf_resolved:.3f}s")
    print(f"plugin pre-fzf total: {capability_done - started:.3f}s")
    print(f"fzf: {fzf or 'not found'}")
    print(f"live reload: {'yes' if live_reload else 'no'}")
    print(
        "If Cmd-G is still slow while plugin pre-fzf total stays low, "
        "the delay is in pane scheduling or terminal rendering rather than transcript parsing."
    )
    return 0


def open_picker() -> int:
    args = [
        "plugin",
        "pane",
        "open",
        "--plugin",
        PLUGIN_ID,
        "--entrypoint",
        "picker",
        "--placement",
        "overlay",
        "--focus",
    ]
    result = run_herdr(args)
    if result.returncode != 0:
        print((result.stderr or result.stdout or "Could not open agent picker").strip(), file=sys.stderr)
    return result.returncode


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else "picker"
    if command == "event":
        return record_event()
    if command == "open":
        return open_picker()
    if command == "picker":
        return picker()
    if command == "print":
        try:
            print_rows(agent_rows())
        except RuntimeError as error:
            print(f"agent-recency: {error}", file=sys.stderr)
            return 1
        return 0
    if command == "diagnose":
        return diagnose_startup()
    if command == "focus" and len(argv) >= 3:
        return focus_after_close(argv[2], argv[3] if len(argv) >= 4 else "")
    print(
        f"usage: {Path(argv[0]).name} [open|picker|print|diagnose|event]",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
