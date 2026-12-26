"""PostToolUse hook for edit_file/write_file: runs ruff check and py_compile on Python files."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

IGNORED_SEGMENTS = ("/migrations/", "/venv/", "/staticfiles/", "/uploads/")


def _emit(payload: dict[str, str]) -> int:
    sys.stdout.write(json.dumps(payload))
    return 0


def _resolve_target(raw_path: str, cwd: str | None, repo_root: Path) -> Path | None:
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        base = Path(cwd) if cwd else repo_root
        candidate = base / candidate
    try:
        resolved = candidate.resolve()
    except OSError:
        return None
    if not resolved.exists() or not resolved.is_file():
        return None
    if resolved.suffix.lower() != ".py":
        return None
    try:
        resolved.relative_to(repo_root)
    except ValueError:
        return None
    normalized = "/" + str(resolved).replace("\\", "/").lower().strip("/") + "/"
    if any(seg in normalized for seg in IGNORED_SEGMENTS):
        return None
    return resolved


def _run_check(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        proc = subprocess.run(  # noqa: S603
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 1, f"Timed out after {timeout}s: {' '.join(cmd)}"
    except OSError as exc:
        return 0, f"Skipped check ({exc})"
    output = "\n".join(part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip())
    return proc.returncode, output


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except (json.JSONDecodeError, OSError, ValueError):
        return _emit({})

    if not isinstance(payload, dict) or payload.get("error"):
        return _emit({})

    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return _emit({})
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return _emit({})

    raw_path = args.get("Path") or args.get("path")
    if not isinstance(raw_path, str) or not raw_path.strip():
        return _emit({})

    repo_root = Path(__file__).resolve().parents[2]
    cwd_raw = payload.get("cwd")
    cwd_str = cwd_raw if isinstance(cwd_raw, str) and cwd_raw.strip() else None
    target = _resolve_target(raw_path.strip(), cwd_str, repo_root)
    if target is None:
        return _emit({})

    issues: list[str] = []
    ruff_rc, ruff_out = _run_check(
        [sys.executable, "-m", "ruff", "check", "--no-fix", "--output-format=concise", str(target)],
        cwd=repo_root,
        timeout=10,
    )
    if ruff_rc != 0 and ruff_out:
        issues.append(f"[ruff]\n{ruff_out}")

    comp_rc, comp_out = _run_check(
        [sys.executable, "-m", "py_compile", str(target)],
        cwd=repo_root,
        timeout=5,
    )
    if comp_rc != 0 and comp_out:
        issues.append(f"[py_compile]\n{comp_out}")

    if not issues:
        return _emit({})

    msg = "Post-edit lint/syntax check failed:\n" + "\n\n".join(issues)
    return _emit({"overwriteResult": msg[:2000]})


if __name__ == "__main__":
    raise SystemExit(main())
