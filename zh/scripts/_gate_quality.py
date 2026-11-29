#!/usr/bin/env python3
"""GodKey Skill — 可插拔质量门禁（qualityGates）与变更范围护栏（scopeLimits）。

保持 100% 语言无关、零第三方依赖（仅用 Python 3.8+ 标准库），
由同目录 `godkey_gate.py` 调用，不在本模块硬编码任何具体语言或项目规则。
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
    """拒绝绝对路径以及在语义上会逃逸根目录的相对 `..` 路径。"""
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
    """将跨平台 glob（支持 `**/` 匹配零层或多层目录、`*` 不跨 `/`）编译为正则。"""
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
    """校验 `.godkey.json` 中的 `qualityGates` 配置并返回归一化列表。"""
    if raw_gates is None:
        return []
    if not isinstance(raw_gates, list):
        raise error_cls(f"配置字段 `qualityGates` 必须为数组：{cfg_path}")

    normalized: List[Dict] = []
    seen_names: Set[str] = set()
    for idx, item in enumerate(raw_gates):
        prefix = f"`qualityGates[{idx}]`"
        if not isinstance(item, dict):
            raise error_cls(f"配置项 {prefix} 必须为 JSON 对象：{cfg_path}")

        unknown_keys = sorted(set(item.keys()) - ALLOWED_QUALITY_GATE_KEYS)
        if unknown_keys:
            raise error_cls(
                f"配置项 {prefix} 包含未知字段：{', '.join(unknown_keys)}"
                f"（允许字段：{', '.join(sorted(ALLOWED_QUALITY_GATE_KEYS))}）：{cfg_path}"
            )

        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise error_cls(f"配置项 {prefix}.name 必须为非空字符串：{cfg_path}")
        name = name.strip()
        if name in seen_names:
            raise error_cls(f"配置项 {prefix}.name 重复（{name}）：{cfg_path}")
        seen_names.add(name)

        command = item.get("command")
        if isinstance(command, str):
            if not command.strip():
                raise error_cls(f"配置项 {prefix}.command 不能为空字符串：{cfg_path}")
        elif isinstance(command, list):
            if not command or not all(isinstance(part, str) and part.strip() for part in command):
                raise error_cls(f"配置项 {prefix}.command 数组必须为非空字符串列表：{cfg_path}")
        else:
            raise error_cls(f"配置项 {prefix}.command 必须为字符串或字符串数组：{cfg_path}")

        raw_modes = item.get("modes", DEFAULT_QUALITY_GATE_MODES)
        if not isinstance(raw_modes, list) or not raw_modes:
            raise error_cls(f"配置项 {prefix}.modes 必须为非空模式列表：{cfg_path}")
        modes: List[str] = []
        for m in raw_modes:
            if not isinstance(m, str) or m not in VALID_GATE_MODES:
                raise error_cls(
                    f"配置项 {prefix}.modes 包含无效模式 `{m}`（允许值：{', '.join(sorted(VALID_GATE_MODES))}）：{cfg_path}"
                )
            if m not in modes:
                modes.append(m)

        timeout = item.get("timeout", DEFAULT_GATE_TIMEOUT_SEC)
        if not _is_number_strict(timeout) or float(timeout) <= 0:
            raise error_cls(f"配置项 {prefix}.timeout 必须为大于 0 的有限数字：{cfg_path}")

        cwd = item.get("cwd", ".")
        if not isinstance(cwd, str) or not cwd.strip():
            raise error_cls(f"配置项 {prefix}.cwd 必须为非空相对路径字符串：{cfg_path}")
        if not _is_safe_relative_cwd(cwd.strip()):
            raise error_cls(f"配置项 {prefix}.cwd `{cwd.strip()}` 必须为项目根内的相对路径（禁止绝对路径或路径穿越）：{cfg_path}")

        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool):
            raise error_cls(f"配置项 {prefix}.enabled 必须为布尔值：{cfg_path}")

        required = item.get("required", True)
        if not isinstance(required, bool):
            raise error_cls(f"配置项 {prefix}.required 必须为布尔值：{cfg_path}")

        raw_when = item.get("whenChanged")
        when_changed: List[str] = []
        if raw_when is not None:
            if not isinstance(raw_when, list) or not all(isinstance(p, str) and p.strip() for p in raw_when):
                raise error_cls(f"配置项 {prefix}.whenChanged 必须为非空字符串数组：{cfg_path}")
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
    """校验 `.godkey.json` 中的 `scopeLimits` 配置并返回归一化字典。"""
    if raw_limits is None:
        return {}
    if not isinstance(raw_limits, dict):
        raise error_cls(f"配置字段 `scopeLimits` 必须为 JSON 对象：{cfg_path}")

    unknown_keys = sorted(set(raw_limits.keys()) - ALLOWED_SCOPE_LIMIT_KEYS)
    if unknown_keys:
        raise error_cls(
            f"配置字段 `scopeLimits` 包含未知字段：{', '.join(unknown_keys)}"
            f"（允许字段：{', '.join(sorted(ALLOWED_SCOPE_LIMIT_KEYS))}）：{cfg_path}"
        )

    result: Dict = {}
    for int_key in ("hotfixMaxFiles", "maxModulesPerPackage", "warnFiles", "blockFiles"):
        if int_key in raw_limits and raw_limits[int_key] is not None:
            val = raw_limits[int_key]
            if not _is_int_strict(val) or int(val) < 1:
                raise error_cls(f"配置字段 `scopeLimits.{int_key}` 必须为 >= 1 的整数：{cfg_path}")
            result[int_key] = int(val)

    if "warnFiles" in result and "blockFiles" in result and result["blockFiles"] < result["warnFiles"]:
        raise error_cls(f"配置字段 `scopeLimits.blockFiles` 不能小于 `warnFiles`：{cfg_path}")

    if "includeTests" in raw_limits and raw_limits["includeTests"] is not None:
        if not isinstance(raw_limits["includeTests"], bool):
            raise error_cls(f"配置字段 `scopeLimits.includeTests` 必须为布尔值：{cfg_path}")
        result["includeTests"] = raw_limits["includeTests"]

    if "modes" in raw_limits and raw_limits["modes"] is not None:
        raw_modes = raw_limits["modes"]
        if not isinstance(raw_modes, list) or not raw_modes:
            raise error_cls(f"配置字段 `scopeLimits.modes` 必须为非空数组：{cfg_path}")
        modes: List[str] = []
        for m in raw_modes:
            if not isinstance(m, str) or m not in VALID_GATE_MODES:
                raise error_cls(
                    f"配置字段 `scopeLimits.modes` 包含无效模式 `{m}`（允许值：{', '.join(sorted(VALID_GATE_MODES))}）：{cfg_path}"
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
    """评估非 hotfix 模式下的变更规模护栏，返回 (warnings, failures)。"""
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

    scope_label = "源码+测试文件" if include_tests else "业务源码文件"
    if block_files is not None and count > block_files:
        failures.append(
            f"变更规模超限（scopeLimits.blockFiles={block_files}）：本次涉及 {count} 个{scope_label}，"
            "超出单次变更上限（不可通过文档豁免绕过）。请按独立功能拆分为小步闭环，避免超大批量并发退化。"
        )
    elif warn_files is not None and count > warn_files:
        warnings.append(
            f"⚠️ 范围警戒（scopeLimits.warnFiles={warn_files}）：本次涉及 {count} 个{scope_label}，"
            "建议评估拆分为独立小包，遵循单包小步闭环节律。"
        )

    if max_modules is not None:
        modules = sorted({m for m in (module_dir_fn(p) for p in code_files) if m})
        if len(modules) > max_modules:
            warnings.append(
                f"⚠️ 跨模块警戒（scopeLimits.maxModulesPerPackage={max_modules}）：本次改动波及 {len(modules)} 个模块"
                f"（{', '.join(modules[:6])}{'...' if len(modules) > 6 else ''}），请确认符合阻塞铁律或拆分功能包。"
            )

    return warnings, failures


def format_quality_config_summary(cfg: Optional[Dict]) -> List[str]:
    """供 `audit` 子命令打印的门禁配置摘要。"""
    if not cfg:
        return []
    gates = cfg.get("qualityGates") or []
    limits = cfg.get("scopeLimits") or {}
    if not gates and not limits:
        return []

    lines: List[str] = ["\n--- 工程质量与范围门禁（.godkey.json）---"]
    if gates:
        enabled_gates = [g for g in gates if g.get("enabled", True)]
        disabled_cnt = len(gates) - len(enabled_gates)
        summary_items = [
            f"{g['name']}({'/'.join(g['modes'])}{', advisory' if not g.get('required', True) else ''})"
            for g in enabled_gates
        ]
        suffix = f"（另 {disabled_cnt} 项已禁用）" if disabled_cnt else ""
        lines.append(
            f"  qualityGates ({len(enabled_gates)} 项启用){suffix}: "
            + (", ".join(summary_items) if summary_items else "（无启用项）")
        )
    else:
        lines.append("  qualityGates (0): （未配置；可在 .godkey.json 接入本项目 lint/typecheck/test 命令）")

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
    """在字符串命令中替换占位符：若两侧已存在引号则不再重复套引号。"""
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
    """展开 `{python}` / `{project_root}` 占位符，返回 (resolved_cmd, use_shell)。"""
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
        return "（无标准输出/错误输出）"
    lines = text.splitlines()
    if len(lines) > MAX_OUTPUT_TAIL_LINES:
        lines = ["...（已截断前序输出）..."] + lines[-MAX_OUTPUT_TAIL_LINES:]
    joined = "\n".join(lines)
    if len(joined) > MAX_OUTPUT_CHARS:
        joined = "...（输出过长，保留末尾）...\n" + joined[-MAX_OUTPUT_CHARS:]
    return joined


def _execute_single_gate(
    gate: Dict,
    project_root: Path,
) -> Tuple[bool, bool, float, str]:
    """执行单条 qualityGate，返回 (ok, timed_out, elapsed_sec, detail)。"""
    cwd_path = (project_root / gate["cwd"]).resolve()
    if not _is_path_within(cwd_path, project_root):
        return False, False, 0.0, f"cwd `{gate['cwd']}` 越界项目根目录（已拦截路径穿越）"
    if not cwd_path.is_dir():
        return False, False, 0.0, f"cwd 目录不存在：{cwd_path}"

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
        return False, False, time.monotonic() - start, f"命令未找到：{exc}"
    except OSError as exc:
        return False, False, time.monotonic() - start, f"命令启动失败：{exc}"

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
        return False, True, elapsed, f"执行超时（>{gate['timeout']:g}s，已终止进程树）\n{summary}"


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
    """按 `.godkey.json` 配置串行执行可插拔质量门禁（不可通过 waiver 绕过）。"""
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
        infos.append(f"质量门禁（qualityGates）：未检测到源码/测试/配置改动，跳过 {len(matched)} 项检查。")
        return True, infos, warnings, failures

    if staged_worktree_dirty:
        warnings.append("⚠️ 检测到工作区存在未暂存改动：质量门禁（qualityGates）基于当前物理工作区执行，而非仅暂存区。")

    infos.append(f"--- 质量门禁（qualityGates | 模式={gate_mode}，共 {len(matched)} 项）---")
    for gate in matched:
        when_patterns = gate.get("whenChanged") or []
        if when_patterns and changed_paths is not None and not _matches_when_changed(changed_paths, when_patterns):
            infos.append(f"  ℹ️ [{gate['name']}] SKIP（未命中 whenChanged 路径）")
            continue

        ok, timed_out, elapsed, detail = _execute_single_gate(gate, project_root)
        if ok:
            infos.append(f"  ✅ [{gate['name']}] PASS ({elapsed:.2f}s)")
        else:
            tag = "TIMEOUT" if timed_out else "FAIL"
            msg = f"质量门禁 [{gate['name']}] {tag} ({elapsed:.2f}s)：{detail}"
            if gate.get("required", True):
                failures.append(msg)
            else:
                warnings.append(f"  ⚠️ [advisory] {msg}")

    return len(failures) == 0, infos, warnings, failures
