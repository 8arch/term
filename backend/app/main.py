"""FastAPI application providing WebSocket PTY terminal and lab inspection APIs."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import struct
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.lab_service import (
    WORKSPACE_DIR,
    get_config_summary,
    get_logs,
    get_service_statuses,
    get_workspace_tree,
    read_workspace_file,
)

try:
    import fcntl
    import pty
    import termios

    HAS_PTY = True
except ImportError:  # Non-POSIX fallback (e.g. local Windows unit check)
    HAS_PTY = False

LOG_FILE = Path("/var/log/lab/backend.log")
FRONTEND_DIR = next(
    (
        candidate
        for candidate in (
            Path("/app/frontend"),
            Path(__file__).resolve().parent.parent.parent / "frontend",
        )
        if candidate.is_dir()
    ),
    Path("/app/frontend"),
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("lab_backend")

app = FastAPI(title="Portable Linux & DevOps Web Lab", version="1.0.0")

if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


def _append_lab_log(message: str) -> None:
    """Write a line to the persistent lab log when running inside the container."""
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(f"{message}\n")
    except OSError:
        pass


def _set_pty_winsize(fd: int, rows: int, cols: int) -> None:
    """Resize the pseudo-terminal window safely."""
    if not HAS_PTY:
        return
    rows = max(10, min(rows, 200))
    cols = max(20, min(cols, 400))
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Container health check endpoint."""
    return {"status": "ok"}


@app.get("/api/status")
def api_status(request: Request) -> dict[str, Any]:
    """Return service statuses, workspace summary, and sandbox Docker containers."""
    headers = dict(request.headers)
    status_data = get_service_statuses(headers)
    workspace_data = get_workspace_tree(max_depth=2)
    return {
        **status_data,
        "workspace": workspace_data,
    }


@app.get("/api/files")
def api_files() -> dict[str, Any]:
    """Return workspace directory tree and Git status."""
    return get_workspace_tree(max_depth=3)


@app.get("/api/files/content")
def api_file_content(path: str) -> JSONResponse:
    """Return safe preview of a file inside /workspace."""
    try:
        data = read_workspace_file(path)
        return JSONResponse(data)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/logs")
def api_logs(lines: int = 80) -> dict[str, Any]:
    """Return backend, inner nginx, and git activity logs."""
    return get_logs(lines=max(10, min(lines, 500)))


@app.get("/api/config")
def api_config(request: Request) -> dict[str, Any]:
    """Return sanitized lab tools and security/access configuration."""
    return get_config_summary(dict(request.headers))


@app.get("/")
async def index() -> FileResponse:
    """Serve the retro-terminal web interface."""
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=404, detail="Frontend index.html not found")
    return FileResponse(str(index_path))


PREVIEW_PROMPT = "\x1b[38;2;229;169;59muser@docker-sandbox\x1b[0m \x1b[38;2;92;168;214m/workspace\x1b[0m \x1b[38;2;229;169;59m$\x1b[0m "


def _run_preview_command(raw_cmd: str) -> tuple[str, bool]:
    """Execute a safe read-only/demo command for Windows host preview mode."""
    cmd = raw_cmd.strip()
    if not cmd:
        return "", False

    parts = cmd.split()
    name = parts[0]

    if name == "clear":
        return "\x1b[2J\x1b[H", False
    if name == "help":
        return (
            "\x1b[38;2;229;169;59mAvailable preview commands:\x1b[0m\r\n"
            "  help              show this help\r\n"
            "  ls / ls -la       list files in /workspace\r\n"
            "  cat <file>        read a file from /workspace\r\n"
            "  pwd | whoami      current directory / user\r\n"
            "  git status        inspect workspace git state\r\n"
            "  clear             clear terminal screen\r\n"
            "  // full bash, docker, nginx, htop activate inside Docker\r\n"
        ), False
    if name == "pwd":
        return "/workspace\r\n", False
    if name == "whoami":
        return "user\r\n", False
    if name == "uname":
        return "Linux docker-sandbox (preview-mode) x86_64 GNU/Linux\r\n", False
    if name == "echo":
        return f"{cmd[4:].strip()}\r\n", False
    if name == "ls":
        tree = get_workspace_tree(max_depth=1)
        entries = tree.get("entries", [])
        if not entries:
            return "// workspace is empty\r\n", False
        lines = []
        for item in entries:
            if item["type"] == "dir":
                lines.append(f"drwxr-xr-x  \x1b[38;2;92;168;214m{item['name']}/\x1b[0m")
            else:
                lines.append(f"-rw-r--r--  {item.get('size', 0):>6}  {item['name']}")
        return "\r\n".join(lines) + "\r\n", False
    if name == "cat":
        if len(parts) < 2:
            return "usage: cat <filename>\r\n", False
        try:
            data = read_workspace_file(parts[1])
            return data["content"].replace("\n", "\r\n") + "\r\n", False
        except (FileNotFoundError, PermissionError) as exc:
            return f"\x1b[31mcat: {exc}\x1b[0m\r\n", False
    if name == "git":
        tree = get_workspace_tree(max_depth=1)
        branch = tree.get("git_branch", "no-git")
        changes = tree.get("git_changes", [])
        if branch == "no-git":
            return "fatal: not a git repository yet (auto-initialized inside Docker container)\r\n", False
        body = "\r\n".join(changes) if changes else "nothing to commit, working tree clean"
        return f"On branch {branch}\r\n{body}\r\n", False
    if name in {"docker", "nginx", "htop", "curl", "wget", "nano"}:
        return (
            f"\x1b[33m[preview] '{name}' runs inside the Linux Docker container.\x1b[0m\r\n"
            "// Start Docker Desktop and run: docker compose up -d --build\r\n"
        ), False

    return f"bash: {name}: command not found in preview (try 'help')\r\n", False


async def _preview_shell_session(websocket: WebSocket) -> None:
    """Provide an inline interactive shell when running outside Linux (Windows preview)."""
    await websocket.send_text(
        "\x1b[90m// [preview mode] Windows host — start Docker Desktop for full Linux/Docker bash\x1b[0m\r\n"
        "\x1b[90m// try: help | ls -la | cat README_LAB.md | pwd | clear\x1b[0m\r\n\r\n"
        + PREVIEW_PROMPT
    )
    buffer = ""
    history: list[str] = []
    hist_idx = 0

    def _replace_line(new_text: str) -> str:
        erase = "\b \b" * len(buffer)
        return erase + new_text

    try:
        while True:
            msg = await websocket.receive_text()
            if msg.startswith("{"):
                try:
                    payload = json.loads(msg)
                    if isinstance(payload, dict) and payload.get("type") == "resize":
                        continue
                except (ValueError, TypeError):
                    pass

            i = 0
            while i < len(msg):
                if msg[i:].startswith("\x1b[A"):  # Up arrow
                    if history and hist_idx > 0:
                        hist_idx -= 1
                        nxt = history[hist_idx]
                        await websocket.send_text(_replace_line(nxt))
                        buffer = nxt
                    i += 3
                    continue
                if msg[i:].startswith("\x1b[B"):  # Down arrow
                    if hist_idx < len(history) - 1:
                        hist_idx += 1
                        nxt = history[hist_idx]
                    else:
                        hist_idx = len(history)
                        nxt = ""
                    await websocket.send_text(_replace_line(nxt))
                    buffer = nxt
                    i += 3
                    continue

                ch = msg[i]
                i += 1

                if ch in ("\r", "\n"):
                    await websocket.send_text("\r\n")
                    cmd = buffer.strip()
                    if cmd:
                        history.append(cmd)
                    hist_idx = len(history)
                    out, should_exit = _run_preview_command(buffer)
                    buffer = ""
                    if out:
                        await websocket.send_text(out)
                    if should_exit:
                        await websocket.close()
                        return
                    await websocket.send_text(PREVIEW_PROMPT)
                elif ch == "\x03":  # Ctrl+C
                    buffer = ""
                    await websocket.send_text("^C\r\n" + PREVIEW_PROMPT)
                elif ch in ("\x7f", "\x08"):  # Backspace
                    if buffer:
                        buffer = buffer[:-1]
                        await websocket.send_text("\b \b")
                elif ch == "\t":
                    matches = [
                        e["name"]
                        for e in get_workspace_tree(max_depth=1).get("entries", [])
                        if e["name"].startswith(buffer.split()[-1] if buffer.split() else "")
                    ]
                    if len(matches) == 1 and buffer.split():
                        prefix = buffer.split()[-1]
                        rest = matches[0][len(prefix):]
                        buffer += rest
                        await websocket.send_text(rest)
                elif ch >= " ":
                    buffer += ch
                    await websocket.send_text(ch)
    except WebSocketDisconnect:
        pass


@app.websocket("/ws/terminal")
async def ws_terminal(websocket: WebSocket) -> None:
    """Attach an interactive bash PTY session to the WebSocket client."""
    await websocket.accept()

    if not HAS_PTY:
        await _preview_shell_session(websocket)
        return

    pid, master_fd = pty.fork()
    if pid == 0:
        # Child process: enter workspace and replace image with interactive login bash
        try:
            os.chdir(str(WORKSPACE_DIR) if WORKSPACE_DIR.is_dir() else "/")
        except OSError:
            pass
        os.environ["TERM"] = "xterm-256color"
        os.environ["COLORTERM"] = "truecolor"
        os.execvp("/bin/bash", ["/bin/bash", "-i"])
        os._exit(1)

    _set_pty_winsize(master_fd, rows=32, cols=100)
    os.set_blocking(master_fd, False)
    _append_lab_log(f"[terminal] session started (pid={pid})")

    loop = asyncio.get_running_loop()
    output_queue: asyncio.Queue[bytes | None] = asyncio.Queue()

    def _on_pty_readable() -> None:
        try:
            chunk = os.read(master_fd, 4096)
            if chunk:
                output_queue.put_nowait(chunk)
            else:
                output_queue.put_nowait(None)
        except BlockingIOError:
            return
        except OSError:
            output_queue.put_nowait(None)

    loop.add_reader(master_fd, _on_pty_readable)

    async def _pty_to_ws() -> None:
        while True:
            chunk = await output_queue.get()
            if chunk is None:
                break
            await websocket.send_text(chunk.decode("utf-8", errors="replace"))

    async def _ws_to_pty() -> None:
        while True:
            msg = await websocket.receive_text()
            if msg.startswith("{"):
                try:
                    payload = json.loads(msg)
                    if isinstance(payload, dict) and payload.get("type") == "resize":
                        cols = int(payload.get("cols", 100))
                        rows = int(payload.get("rows", 32))
                        _set_pty_winsize(master_fd, rows=rows, cols=cols)
                        continue
                except (ValueError, TypeError):
                    pass
            os.write(master_fd, msg.encode("utf-8"))

    reader_task = asyncio.create_task(_pty_to_ws())
    writer_task = asyncio.create_task(_ws_to_pty())

    try:
        done, pending = await asyncio.wait(
            [reader_task, writer_task],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        for task in done:
            # Propagate unexpected errors cleanly except WebSocketDisconnect
            exc = task.exception()
            if exc and not isinstance(exc, WebSocketDisconnect):
                logger.debug("Terminal task ended: %s", exc)
    except WebSocketDisconnect:
        pass
    finally:
        try:
            loop.remove_reader(master_fd)
        except Exception:
            pass
        try:
            os.close(master_fd)
        except OSError:
            pass
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            os.waitpid(pid, 0)
        except OSError:
            pass
        _append_lab_log(f"[terminal] session closed (pid={pid})")
