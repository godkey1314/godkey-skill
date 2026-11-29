#!/usr/bin/env python3
"""GodKey Skill — Pluggable Quality Gates (qualityGates) & Scope Guardrails (scopeLimits).

100% language-agnostic, zero third-party dependencies (Python 3.8+ stdlib only).
Invoked by sibling `godkey_gate.py`; never hardcodes language- or project-specific rules.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple, Type

VALID_GATE_MODES: Set[str] = {"commit", "archive", "strict", "hotfix"}
ALLOWED_QUALITY_GATE_KEYS: Set[str] = {
    "name", "command", "modes", "timeout", "cwd", "enabled", "required", "whenChanged",
}
ALLOWED_SCOPE_LIMIT_KEYS: Set[str] = {
    "hotfixMaxFiles", "maxModulesPerPackage", "warnFiles", "blockFiles", "modes", "includeTests",
}
DEFAULT_QUALITY_GATE_MODES: List[str] = ["archive", "strict"]
DEFAULT_SCOPE_LIMIT_MODES: List[str] = ["commit", "archive", "strict"]
DEFAULT_GATE_TIMEOUT_SEC: float = 300.0
MAX_OUTPUT_TAIL_LINES: int = 20
MAX_OUTPUT_CHARS: int = 1600


def _is_int_strict(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number_strict(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _is_path_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _is_safe_relative_cwd(cwd: str) -> bool:
    """Reject absolute paths and relative paths that escape project root via `..`."""
    p = Path(cwd)
    if p.is_absolute():
        return False
    norm = os.path.normpath(cwd.replace("\\", "/")).replace("\\", "/")
    if norm == ".." or norm.startswith("../"):
        return False
    return True


def _strip_dot_slash(path_str: str) -> str:
    s = path_str.replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s


def _glob_to_regex(pattern: str) -> re.Pattern:
    """Compile cross-platform glob (`**/` matches zero or more directories; `*` does not cross `/`)."""
    pat = _strip_dot_slash(pattern)
    out: List[str] = ["^"]
    i = 0
    n = len(pat)
    while i < n:
        c = pat[i]
        if c == "*":
            if i + 1 < n and pat[i + 1] == "*":
                if i + 2 < n and pat[i + 2] == "/":
                    out.append("(?:.*/)?")
                    i += 3
                else:
                    out.append(".*")
                    i += 2
            else:
                out.append("[^/]*")
                i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "[":
            j = i + 1
            if j < n and pat[j] in ("!", "^"):
                j += 1
            if j < n and pat[j] == "]":
                j += 1
            while j < n and pat[j] != "]":
                j += 1
            if j >= n:
                out.append(re.escape(c))
                i += 1
            else:
                stuff = pat[i + 1 : j].replace("\\", "\\\\")
                if stuff.startswith("!"):
                    stuff = "^" + stuff[1:]
                out.append(f"[{stuff}]")
                i = j + 1
        else:
            out.append(re.escape(c))
            i += 1
    out.append("$")
    return re.compile("".join(out))


def validate_quality_gates_config(
    raw_gates: object,
    cfg_path: Path,
    error_cls: Type[Exception],
) -> List[Dict]:
    """Validate `.godkey.json` `qualityGates` and return normalized entries."""
    if raw_gates is None:
        return []
    if not isinstance(raw_gates, list):
        raise error_cls(f"Config field `qualityGates` must be an array: {cfg_path}")

    normalized: List[Dict] = []
    seen_names: Set[str] = set()
    for idx, item in enumerate(raw_gates):
        prefix = f"`qualityGates[{idx}]`"
        if not isinstance(item, dict):
            raise error_cls(f"Config item {prefix} must be a JSON object: {cfg_path}")

        unknown_keys = sorted(set(item.keys()) - ALLOWED_QUALITY_GATE_KEYS)
        if unknown_keys:
            raise error_cls(
                f"Config item {prefix} has unknown field(s): {', '.join(unknown_keys)} "
                f"(allowed: {', '.join(sorted(ALLOWED_QUALITY_GATE_KEYS))}): {cfg_path}"
            )

        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise error_cls(f"Config item {prefix}.name must be a non-empty string: {cfg_path}")
        name = name.strip()
        if name in seen_names:
            raise error_cls(f"Duplicate config item {prefix}.name ({name}): {cfg_path}")
        seen_names.add(name)

        command = item.get("command")
        if isinstance(command, str):
            if not command.strip():
                raise error_cls(f"Config item {prefix}.command cannot be empty: {cfg_path}")
        elif isinstance(command, list):
            if not command or not all(isinstance(part, str) and part.strip() for part in command):
                raise error_cls(f"Config item {prefix}.command array must contain non-empty strings: {cfg_path}")
        else:
            raise error_cls(f"Config item {prefix}.command must be a string or list of strings: {cfg_path}")

        raw_modes = item.get("modes", DEFAULT_QUALITY_GATE_MODES)
        if not isinstance(raw_modes, list) or not raw_modes:
            raise error_cls(f"Config item {prefix}.modes must be a non-empty list: {cfg_path}")
        modes: List[str] = []
        for m in raw_modes:
            if not isinstance(m, str) or m not in VALID_GATE_MODES:
                raise error_cls(
                    f"Config item {prefix}.modes contains invalid mode `{m}` "
                    f"(allowed: {', '.join(sorted(VALID_GATE_MODES))}): {cfg_path}"
                )
            if m not in modes:
                modes.append(m)

        timeout = item.get("timeout", DEFAULT_GATE_TIMEOUT_SEC)
        if not _is_number_strict(timeout) or float(timeout) <= 0:
            raise error_cls(f"Config item {prefix}.timeout must be a finite number > 0: {cfg_path}")

        cwd = item.get("cwd", ".")
        if not isinstance(cwd, str) or not cwd.strip():
            raise error_cls(f"Config item {prefix}.cwd must be a non-empty relative path string: {cfg_path}")
        if not _is_safe_relative_cwd(cwd.strip()):
            raise error_cls(
                f"Config item {prefix}.cwd `{cwd.strip()}` must stay relative inside project root "
                f"(absolute paths and path traversal are forbidden): {cfg_path}"
            )

        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool):
            raise error_cls(f"Config item {prefix}.enabled must be a boolean: {cfg_path}")

        required = item.get("required", True)
        if not isinstance(required, bool):
            raise error_cls(f"Config item {prefix}.required must be a boolean: {cfg_path}")

        raw_when = item.get("whenChanged")
        when_changed: List[str] = []
        if raw_when is not None:
            if not isinstance(raw_when, list) or not all(isinstance(p, str) and p.strip() for p in raw_when):
                raise error_cls(f"Config item {prefix}.whenChanged must be a list of non-empty strings: {cfg_path}")
            when_changed = [p.strip() for p in raw_when]

        normalized.append(
            {
                "name": name,
                "command": command,
                "modes": modes,
                "timeout": float(timeout),
                "cwd": cwd.strip(),
                "enabled": enabled,
                "required": required,
                "whenChanged": when_changed,
            }
        )
    return normalized


def validate_scope_limits_config(
    raw_limits: object,
    cfg_path: Path,
    error_cls: Type[Exception],
) -> Dict:
    """Validate `.godkey.json` `scopeLimits` and return normalized dict."""
    if raw_limits is None:
        return {}
    if not isinstance(raw_limits, dict):
        raise error_cls(f"Config field `scopeLimits` must be a JSON object: {cfg_path}")

    unknown_keys = sorted(set(raw_limits.keys()) - ALLOWED_SCOPE_LIMIT_KEYS)
    if unknown_keys:
        raise error_cls(
            f"Config field `scopeLimits` has unknown field(s): {', '.join(unknown_keys)} "
            f"(allowed: {', '.join(sorted(ALLOWED_SCOPE_LIMIT_KEYS))}): {cfg_path}"
        )

    result: Dict = {}
    for int_key in ("hotfixMaxFiles", "maxModulesPerPackage", "warnFiles", "blockFiles"):
        if int_key in raw_limits and raw_limits[int_key] is not None:
            val = raw_limits[int_key]
            if not _is_int_strict(val) or int(val) < 1:
                raise error_cls(f"Config field `scopeLimits.{int_key}` must be an integer >= 1: {cfg_path}")
            result[int_key] = int(val)

    if "warnFiles" in result and "blockFiles" in result and result["blockFiles"] < result["warnFiles"]:
        raise error_cls(f"Config field `scopeLimits.blockFiles` cannot be smaller than `warnFiles`: {cfg_path}")

    if "includeTests" in raw_limits and raw_limits["includeTests"] is not None:
        if not isinstance(raw_limits["includeTests"], bool):
            raise error_cls(f"Config field `scopeLimits.includeTests` must be a boolean: {cfg_path}")
        result["includeTests"] = raw_limits["includeTests"]

    if "modes" in raw_limits and raw_limits["modes"] is not None:
        raw_modes = raw_limits["modes"]
        if not isinstance(raw_modes, list) or not raw_modes:
            raise error_cls(f"Config field `scopeLimits.modes` must be a non-empty list: {cfg_path}")
        modes: List[str] = []
        for m in raw_modes:
            if not isinstance(m, str) or m not in VALID_GATE_MODES:
                raise error_cls(
                    f"Config field `scopeLimits.modes` contains invalid mode `{m}` "
                    f"(allowed: {', '.join(sorted(VALID_GATE_MODES))}): {cfg_path}"
                )
            if m not in modes:
                modes.append(m)
        result["modes"] = modes

    return result


def get_hotfix_max_files(cfg: Optional[Dict]) -> int:
    if not cfg:
        return 1
    limits = cfg.get("scopeLimits") or {}
    val = limits.get("hotfixMaxFiles", 1)
    return int(val) if _is_int_strict(val) and int(val) >= 1 else 1


def evaluate_scope_limits(
    code_files: Sequence[str],
    test_files: Sequence[str],
    cfg: Optional[Dict],
    gate_mode: str,
    module_dir_fn: Callable[[str], Optional[str]],
) -> Tuple[List[str], List[str]]:
    """Evaluate non-hotfix change scope guardrails; return (warnings, failures)."""
    warnings: List[str] = []
    failures: List[str] = []
    if not cfg or gate_mode == "hotfix":
        return warnings, failures

    limits = cfg.get("scopeLimits") or {}
    if not limits:
        return warnings, failures

    modes = limits.get("modes", DEFAULT_SCOPE_LIMIT_MODES)
    if gate_mode not in modes:
        return warnings, failures

    include_tests = bool(limits.get("includeTests", False))
    target_files = list(code_files) + (list(test_files) if include_tests else [])
    count = len(target_files)

    block_files = limits.get("blockFiles")
    warn_files = limits.get("warnFiles")
    max_modules = limits.get("maxModulesPerPackage")

    scope_label = "code + test files" if include_tests else "business code files"
    if block_files is not None and count > block_files:
        failures.append(
            f"Scope limit exceeded (scopeLimits.blockFiles={block_files}): {count} {scope_label} changed "
            "(cannot be waived). Split into smaller single-package deliverables."
        )
    elif warn_files is not None and count > warn_files:
        warnings.append(
            f"SCOPE WARNING (scopeLimits.warnFiles={warn_files}): {count} {scope_label} changed; "
            "consider splitting into smaller single-package deliverables."
        )

    if max_modules is not None:
        modules = sorted({m for m in (module_dir_fn(p) for p in code_files) if m})
        if len(modules) > max_modules:
            warnings.append(
                f"CROSS-MODULE WARNING (scopeLimits.maxModulesPerPackage={max_modules}): "
                f"{len(modules)} modules touched ({', '.join(modules[:6])}{'...' if len(modules) > 6 else ''}); "
                "confirm scope per stopping rules or split packages."
            )

    return warnings, failures


def format_quality_config_summary(cfg: Optional[Dict]) -> List[str]:
    """Build summary lines for `audit` output."""
    if not cfg:
        return []
    gates = cfg.get("qualityGates") or []
    limits = cfg.get("scopeLimits") or {}
    if not gates and not limits:
        return []

    lines: List[str] = ["\n--- Engineering Quality & Scope Gates (.godkey.json) ---"]
    if gates:
        enabled_gates = [g for g in gates if g.get("enabled", True)]
        disabled_cnt = len(gates) - len(enabled_gates)
        summary_items = [
            f"{g['name']}({'/'.join(g['modes'])}{', advisory' if not g.get('required', True) else ''})"
            for g in enabled_gates
        ]
        suffix = f" ({disabled_cnt} disabled)" if disabled_cnt else ""
        lines.append(
            f"  qualityGates ({len(enabled_gates)} enabled){suffix}: "
            + (", ".join(summary_items) if summary_items else "(none enabled)")
        )
    else:
        lines.append("  qualityGates (0): (not configured; plug in project lint/typecheck/test commands in .godkey.json)")

    if limits:
        parts = [f"{k}={v}" for k, v in limits.items()]
        lines.append(f"  scopeLimits: {', '.join(parts)}")
    return lines


def _matches_when_changed(changed_paths: Sequence[str], patterns: Sequence[str]) -> bool:
    if not patterns:
        return True
    compiled = [(_strip_dot_slash(pat), _glob_to_regex(pat)) for pat in patterns]
    for raw in changed_paths:
        norm = _strip_dot_slash(raw)
        base = norm.rsplit("/", 1)[-1]
        for pat_norm, regex in compiled:
            if regex.match(norm):
                return True
            if "/" not in pat_norm and regex.match(base):
                return True
    return False


def _replace_shell_placeholder(cmd_str: str, token: str, value: str) -> str:
    """Replace placeholder in string commands without double-quoting already quoted tokens."""
    pattern = re.compile(r'(["\']?)' + re.escape(token) + r'(["\']?)')

    def _sub(match: re.Match) -> str:
        left, right = match.group(1), match.group(2)
        if left or right:
            return f"{left}{value}{right}"
        if any(ch.isspace() for ch in value):
            return f'"{value}"'
        return value

    return pattern.sub(_sub, cmd_str)


def _render_command(command: object, project_root: Path) -> Tuple[object, bool]:
    """Expand `{python}` / `{project_root}` placeholders; return (resolved_cmd, use_shell)."""
    py_exe = sys.executable
    root_str = str(project_root)

    if isinstance(command, str):
        rendered = _replace_shell_placeholder(command, "{python}", py_exe)
        rendered = _replace_shell_placeholder(rendered, "{project_root}", root_str)
        return rendered, True

    assert isinstance(command, list)
    parts = [
        str(p).replace("{python}", py_exe).replace("{project_root}", root_str)
        for p in command
    ]
    if os.name == "nt" and parts:
        resolved = shutil.which(parts[0])
        if resolved:
            parts[0] = resolved
    return parts, False


def _kill_process_tree(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            res = subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
                timeout=10,
            )
            if res.returncode != 0 and proc.poll() is None:
                proc.kill()
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _summarize_output(stdout: str, stderr: str) -> str:
    combined_parts = []
    if stdout and stdout.strip():
        combined_parts.append(stdout.strip())
    if stderr and stderr.strip():
        combined_parts.append(stderr.strip())
    text = "\n".join(combined_parts).strip()
    if not text:
        return "(no stdout/stderr output)"
    lines = text.splitlines()
    if len(lines) > MAX_OUTPUT_TAIL_LINES:
        lines = ["...(truncated earlier output)..."] + lines[-MAX_OUTPUT_TAIL_LINES:]
    joined = "\n".join(lines)
    if len(joined) > MAX_OUTPUT_CHARS:
        joined = "...(output too long, showing tail)...\n" + joined[-MAX_OUTPUT_CHARS:]
    return joined


def _execute_single_gate(
    gate: Dict,
    project_root: Path,
) -> Tuple[bool, bool, float, str]:
    """Run a single qualityGate; return (ok, timed_out, elapsed_sec, detail)."""
    cwd_path = (project_root / gate["cwd"]).resolve()
    if not _is_path_within(cwd_path, project_root):
        return False, False, 0.0, f"cwd `{gate['cwd']}` escapes project root (path traversal blocked)"
    if not cwd_path.is_dir():
        return False, False, 0.0, f"cwd directory does not exist: {cwd_path}"

    cmd, use_shell = _render_command(gate["command"], project_root)
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("NO_COLOR", "1")

    popen_kwargs: Dict = {
        "cwd": str(cwd_path),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "env": env,
        "shell": use_shell,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen_kwargs["start_new_session"] = True

    start = time.monotonic()
    try:
        proc = subprocess.Popen(cmd, **popen_kwargs)
    except FileNotFoundError as exc:
        return False, False, time.monotonic() - start, f"command not found: {exc}"
    except OSError as exc:
        return False, False, time.monotonic() - start, f"failed to launch command: {exc}"

    try:
        stdout, stderr = proc.communicate(timeout=gate["timeout"])
        elapsed = time.monotonic() - start
        if proc.returncode == 0:
            return True, False, elapsed, ""
        summary = _summarize_output(stdout, stderr)
        return False, False, elapsed, f"exit={proc.returncode}\n{summary}"
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc)
        try:
            stdout, stderr = proc.communicate(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    try:
                        pipe.close()
                    except Exception:
                        pass
            stdout, stderr = "", ""
        elapsed = time.monotonic() - start
        summary = _summarize_output(stdout, stderr)
        return False, True, elapsed, f"timed out (>{gate['timeout']:g}s, process tree terminated)\n{summary}"


def run_quality_gates(
    project_root: Path,
    cfg: Optional[Dict],
    gate_mode: str,
    *,
    changed_paths: Optional[Sequence[str]] = None,
    is_pure_docs: bool = False,
    staged_worktree_dirty: bool = False,
    force_run: bool = False,
) -> Tuple[bool, List[str], List[str], List[str]]:
    """Run configured `.godkey.json` quality gates sequentially (cannot be waived)."""
    infos: List[str] = []
    warnings: List[str] = []
    failures: List[str] = []

    if not cfg:
        return True, infos, warnings, failures

    all_gates: List[Dict] = cfg.get("qualityGates") or []
    matched = [
        g for g in all_gates
        if g.get("enabled", True) and gate_mode in g.get("modes", DEFAULT_QUALITY_GATE_MODES)
    ]
    if not matched:
        return True, infos, warnings, failures

    if is_pure_docs and not force_run:
        infos.append(f"Quality gates (qualityGates): no code/test/config changes detected; skipped {len(matched)} gate(s).")
        return True, infos, warnings, failures

    if staged_worktree_dirty:
        warnings.append("Unstaged working tree changes detected: qualityGates run against working tree files, not staged index only.")

    infos.append(f"--- Quality Gates (qualityGates | mode={gate_mode}, total={len(matched)}) ---")
    for gate in matched:
        when_patterns = gate.get("whenChanged") or []
        if when_patterns and changed_paths is not None and not _matches_when_changed(changed_paths, when_patterns):
            infos.append(f"  SKIP [{gate['name']}] (no matching whenChanged path)")
            continue

        ok, timed_out, elapsed, detail = _execute_single_gate(gate, project_root)
        if ok:
            infos.append(f"  OK [{gate['name']}] PASS ({elapsed:.2f}s)")
        else:
            tag = "TIMEOUT" if timed_out else "FAIL"
            msg = f"Quality gate [{gate['name']}] {tag} ({elapsed:.2f}s): {detail}"
            if gate.get("required", True):
                failures.append(msg)
            else:
                warnings.append(f"[advisory] {msg}")

    return len(failures) == 0, infos, warnings, failures
