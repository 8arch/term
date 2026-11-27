"""Service helpers for container status, workspace files, logs, and config inspection."""

from __future__ import annotations

import os
import socket
import subprocess
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

WORKSPACE_DIR = Path(os.environ.get("WORKSPACE_DIR", "/workspace")).resolve()
DOCKER_HOST = os.environ.get("DOCKER_HOST", "tcp://docker-dind:2375")
MAX_PREVIEW_BYTES = 100 * 1024


def _run_cmd(args: list[str], cwd: Path | None = None, timeout: float = 3.0) -> tuple[bool, str]:
    """Run a subprocess safely and return (success, combined_output)."""
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = (proc.stdout or proc.stderr or "").strip()
        return proc.returncode == 0, output
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)


def _tcp_reachable(host: str, port: int, timeout: float = 0.8) -> bool:
    """Check whether a TCP service endpoint is accepting connections."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _http_ok(url: str, timeout: float = 0.8) -> tuple[bool, str]:
    """Check whether an HTTP health endpoint returns 200 OK."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read(256).decode("utf-8", errors="replace").strip()
            return resp.status == 200, body
    except (urllib.error.URLError, OSError) as exc:
        return False, str(exc)


def _get_tool_version(args: list[str]) -> str:
    """Return a single-line tool version string or 'not installed'."""
    ok, out = _run_cmd(args, timeout=2.0)
    if not ok or not out:
        return "not available"
    return out.splitlines()[0].strip()


def get_service_statuses(headers: dict[str, str] | None = None) -> dict[str, Any]:
    """Collect live status for lab infrastructure services and sandbox Docker containers."""
    headers = {k.lower(): v for k, v in (headers or {}).items()}

    # Skip container-network DNS probes when running in Windows local preview
    if os.name == "nt":
        nginx_ok = "x-forwarded-for" in headers
        dind_ok = False
        tunnel_ready, tunnel_note = False, "preview mode"
    else:
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_nginx = pool.submit(_tcp_reachable, "nginx-proxy", 80)
            f_dind = pool.submit(_tcp_reachable, "docker-dind", 2375)
            f_tunnel = pool.submit(_http_ok, "http://cloudflared-tunnel:2000/ready")
            nginx_ok = f_nginx.result() or "x-forwarded-for" in headers
            dind_ok = f_dind.result()
            tunnel_ready, tunnel_note = f_tunnel.result()

    backend_ok = True
    tunnel_token_set = os.environ.get("CLOUDFLARE_TUNNEL_TOKEN_SET", "").lower() == "true"
    tunnel_ok = tunnel_ready or ("cf-ray" in headers)

    workspace_ok = WORKSPACE_DIR.is_dir()

    services = [
        {
            "id": "nginx-proxy",
            "icon": "📦",
            "name": "nginx-proxy",
            "role": "Reverse Proxy + Basic Auth",
            "running": nginx_ok,
            "detail": "active on :80" if nginx_ok else "unreachable",
        },
        {
            "id": "python-backend",
            "icon": "🐍",
            "name": "python-backend",
            "role": "FastAPI + WebSocket PTY",
            "running": backend_ok,
            "detail": "listening on :8000",
        },
        {
            "id": "cloudflared-tunnel",
            "icon": "🔧",
            "name": "cloudflared-tunnel",
            "role": "Cloudflare Zero-Trust Tunnel",
            "running": tunnel_ok,
            "detail": "tunnel connected"
            if tunnel_ok
            else ("token missing (.env)" if not tunnel_token_set else f"waiting ({tunnel_note})"),
        },
        {
            "id": "workspace",
            "icon": "📁",
            "name": "workspace",
            "role": "Persistent Lab Volume",
            "running": workspace_ok,
            "detail": str(WORKSPACE_DIR),
        },
        {
            "id": "docker-dind",
            "icon": "🐳",
            "name": "docker-dind",
            "role": "Isolated Docker Sandbox",
            "running": dind_ok,
            "detail": DOCKER_HOST if dind_ok else "daemon starting...",
        },
    ]

    # Core 4 services from spec (nginx-proxy, python-backend, cloudflared-tunnel, workspace)
    core_services = services[:4]
    running_core = sum(1 for s in core_services if s["running"])

    sandbox_containers: list[dict[str, str]] = []
    docker_ps_raw = "// docker-dind is initializing..."
    if dind_ok:
        ok, raw = _run_cmd(
            ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"],
            timeout=3.0,
        )
        if ok:
            docker_ps_raw = raw or "// no user containers running yet (try: docker run -d -p 8081:80 nginx)"
            for line in raw.splitlines():
                parts = line.split("\t")
                if len(parts) >= 3:
                    sandbox_containers.append(
                        {
                            "name": parts[0],
                            "image": parts[1],
                            "status": parts[2],
                            "ports": parts[3] if len(parts) > 3 else "",
                        }
                    )
        else:
            docker_ps_raw = f"// docker query failed: {raw}"

    return {
        "running_count": running_core,
        "total_count": len(core_services),
        "services": services,
        "sandbox_containers": sandbox_containers,
        "docker_ps_raw": docker_ps_raw,
    }


def get_workspace_tree(max_depth: int = 3) -> dict[str, Any]:
    """Return workspace directory entries and live Git status."""
    entries: list[dict[str, Any]] = []
    if WORKSPACE_DIR.is_dir():
        root_depth = len(WORKSPACE_DIR.parts)
        for current_root, dirs, files in os.walk(WORKSPACE_DIR):
            dirs[:] = sorted(d for d in dirs if d != ".git" and not d.startswith("__pycache__"))
            files = sorted(files)

            cur_path = Path(current_root)
            depth = len(cur_path.parts) - root_depth
            if depth > max_depth:
                dirs[:] = []
                continue

            if cur_path != WORKSPACE_DIR:
                entries.append(
                    {
                        "path": cur_path.relative_to(WORKSPACE_DIR).as_posix(),
                        "name": cur_path.name,
                        "type": "dir",
                        "depth": depth,
                    }
                )

            for fname in files:
                fpath = cur_path / fname
                try:
                    size = fpath.stat().st_size
                except OSError:
                    size = 0
                entries.append(
                    {
                        "path": fpath.relative_to(WORKSPACE_DIR).as_posix(),
                        "name": fname,
                        "type": "file",
                        "depth": depth + 1,
                        "size": size,
                    }
                )

    git_branch = "no-git"
    git_changes: list[str] = []
    if (WORKSPACE_DIR / ".git").exists():
        ok_b, branch_out = _run_cmd(["git", "-C", str(WORKSPACE_DIR), "rev-parse", "--abbrev-ref", "HEAD"])
        git_branch = branch_out if ok_b and branch_out else "main (unborn)"
        ok_s, status_out = _run_cmd(["git", "-C", str(WORKSPACE_DIR), "status", "--short"])
        if ok_s and status_out:
            git_changes = status_out.splitlines()[:30]

    return {
        "root": str(WORKSPACE_DIR),
        "entries": entries[:150],
        "git_branch": git_branch,
        "git_changes": git_changes,
    }


def read_workspace_file(rel_path: str) -> dict[str, Any]:
    """Safely read a text file inside WORKSPACE_DIR."""
    cleaned = rel_path.strip().lstrip("/")
    target = (WORKSPACE_DIR / cleaned).resolve()
    if not target.is_relative_to(WORKSPACE_DIR):
        raise PermissionError("Access outside /workspace is blocked")
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {cleaned}")

    raw = target.read_bytes()
    truncated = len(raw) > MAX_PREVIEW_BYTES
    snippet = raw[:MAX_PREVIEW_BYTES]
    try:
        content = snippet.decode("utf-8")
    except UnicodeDecodeError:
        return {
            "path": cleaned,
            "binary": True,
            "size": len(raw),
            "truncated": truncated,
            "content": "// binary file preview not supported",
        }

    return {
        "path": cleaned,
        "binary": False,
        "size": len(raw),
        "truncated": truncated,
        "content": content,
    }


def _tail_file(path: Path, limit: int = 80) -> list[str]:
    """Read last N lines of a log file if it exists."""
    if not path.is_file():
        return [f"// log file not created yet: {path}"]
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return lines[-limit:] if lines else [f"// {path.name} is empty"]
    except OSError as exc:
        return [f"// cannot read {path}: {exc}"]


def get_logs(lines: int = 80) -> dict[str, Any]:
    """Collect logs from backend, inner nginx, and workspace git history."""
    backend_log = _tail_file(Path("/var/log/lab/backend.log"), lines)
    nginx_access = _tail_file(Path("/var/log/nginx/access.log"), lines)
    nginx_error = _tail_file(Path("/var/log/nginx/error.log"), lines)

    ok_git, git_log = _run_cmd(
        ["git", "-C", str(WORKSPACE_DIR), "log", "--oneline", "-n", "15"],
        timeout=2.0,
    )
    git_lines = git_log.splitlines() if ok_git and git_log else ["// no git commits in /workspace yet"]

    return {
        "backend": backend_log,
        "inner_nginx_access": nginx_access,
        "inner_nginx_error": nginx_error,
        "git_history": git_lines,
    }


def get_config_summary(headers: dict[str, str] | None = None) -> dict[str, Any]:
    """Return sanitized runtime environment, tool versions, and security status."""
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    inner_nginx_ok, _ = _run_cmd(["pgrep", "-x", "nginx"])
    inner_nginx_test_ok, inner_nginx_test_out = _run_cmd(["nginx", "-t"])

    return {
        "tools": {
            "python": _get_tool_version(["python3", "--version"]),
            "git": _get_tool_version(["git", "--version"]),
            "nginx": _get_tool_version(["nginx", "-v"]),
            "docker_cli": _get_tool_version(["docker", "--version"]),
            "docker_compose": _get_tool_version(["docker", "compose", "version"]),
            "bash": _get_tool_version(["bash", "--version"]),
        },
        "inner_nginx": {
            "running": inner_nginx_ok,
            "config_valid": inner_nginx_test_ok,
            "test_output": inner_nginx_test_out,
        },
        "security": {
            "nginx_basic_auth": os.environ.get("BASIC_AUTH_ENABLED", "true").lower() == "true",
            "tunnel_configured": os.environ.get("CLOUDFLARE_TUNNEL_TOKEN_SET", "").lower() == "true",
            "request_via_cloudflare": "cf-ray" in headers or "cf-connecting-ip" in headers,
            "request_via_nginx": "x-forwarded-for" in headers or "x-real-ip" in headers,
            "client_ip": headers.get("cf-connecting-ip") or headers.get("x-real-ip") or "local",
            "host": headers.get("host", "localhost"),
        },
        "workspace_dir": str(WORKSPACE_DIR),
        "docker_host": DOCKER_HOST,
    }
