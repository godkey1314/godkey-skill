#!/usr/bin/env python3
"""GodKey Skill — Orchestration config validation & cross-harness engine guard (Antigravity / Claude Code).

Responsibilities:
1. Validate `.godkey.json` optional `orchestration` (default `single`, opt-in `auto`/`orchestrator` thresholds) and `guard` flags (incl. `requiredStandards` and 3-state `blockLeadSourceEdits`);
2. Act as the cross-harness lifecycle hook handler (`godkey_gate.py guard`):
   - Compaction recovery: single-pass streaming scan for `CHECKPOINT` / `compact_boundary` and re-injection, with stop-loss alerts after repeated compactions;
   - Pre-edit hard gate:
     * Read-only subagents (`reviewer` / `explorer`) are blocked from editing ANY repo file or global/external guard files;
     * Protected guard/gate configs & scripts (repo & global `.agents/hooks.json`, `.claude/settings*.json`,
       `.gemini/**/hooks.json`, `.git/hooks/*`, `.godkey.json`, and external `skill_root/scripts/*`) are denied for
       subagents and require explicit confirmation (Antigravity `force_ask` / Claude `ask`);
     * Block business source/config edits until `SKILL.md` and role-required `requiredStandards` have been read in this window;
     * Enforce 3-state `guard.blockLeadSourceEdits` (`false` default / `"orchestrator"` / `true`) for Lead edits outside `godkey-lead-owned`;
     * Opt-in `guard.requireArchiveApproval` (`false` default): when enabled and hooks reinstalled, intercepts shell `godkey_gate.py archive` calls (denies subagents, requires Lead confirmation);
   - Subagent protocol injection: inject standards paths & role invariants via Antigravity `overwrite.Prompt` (with multi-workspace deduplication & full-skeleton anti-spoof checks) or
     Claude Code `SubagentStart` `additionalContext` (neutral protocol for `general-purpose` to prevent blind-review leaks);
   - Stop gate: only enforce commit-mode sync/quality gates when the Git working tree has actual uncommitted changes
     AND the current window executed a write tool or dispatched a non-read-only Worker subagent (never falls back to
     `HEAD~1..HEAD` on clean Q&A turns).
3. Provide `install-harness-hooks` for non-destructive installation of `.agents/hooks.json` and `.claude/settings.json`.

Pure Python 3.8+ standard library, zero external dependencies, strict one-way DAG from `godkey_gate.py`.
"""

from __future__ import annotations

import fnmatch
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Type

VALID_ORCHESTRATION_MODES: Set[str] = {"auto", "single", "orchestrator"}
ALLOWED_ORCHESTRATION_KEYS: Set[str] = {
    "mode",
    "autoTriggerFiles",
    "autoTriggerModules",
    "allowExplorerRecon",
}
ALLOWED_GUARD_KEYS: Set[str] = {
    "requireSkillRead",
    "injectSubagentProtocol",
    "enforceCompactionRecovery",
    "blockLeadSourceEdits",
    "requiredStandards",
    "requireArchiveApproval",
}
ALLOWED_REQUIRED_STANDARDS_ROLES: Set[str] = {
    "always",
    "lead",
    "worker",
    "reviewer",
    "explorer",
}

DEFAULT_ORCHESTRATION: Dict[str, Any] = {
    "mode": "single",
    "autoTriggerFiles": 12,
    "autoTriggerModules": 3,
    "allowExplorerRecon": True,
}
DEFAULT_GUARD: Dict[str, Any] = {
    "requireSkillRead": True,
    "injectSubagentProtocol": True,
    "enforceCompactionRecovery": True,
    "blockLeadSourceEdits": False,
    "requiredStandards": None,
    "requireArchiveApproval": False,
}

ANTIGRAVITY_HOOK_KEY = "godkey-guard"
ANTIGRAVITY_PRETOOL_MATCHER = (
    "edit_file|write_file|write_to_file|replace_file_content|multi_replace_file_content|invoke_subagent"
)
ANTIGRAVITY_PRETOOL_WITH_SHELL_MATCHER = f"{ANTIGRAVITY_PRETOOL_MATCHER}|run_command"
CLAUDE_PRETOOL_MATCHER = "Edit|Write|MultiEdit|NotebookEdit|Agent|Task"
CLAUDE_PRETOOL_WITH_SHELL_MATCHER = f"{CLAUDE_PRETOOL_MATCHER}|Bash"
CLAUDE_MANAGED_TOKEN = "godkey_gate.py"

SUBAGENT_ROLE_RE = re.compile(r"\[GODKEY-SUBAGENT-ROLE:\s*(worker|reviewer|explorer)\s*\]", re.IGNORECASE)
LEADING_ROLE_TAG_RE = re.compile(
    r"^(?:\s*\[GODKEY-SUBAGENT-ROLE:\s*(?:worker|reviewer|explorer)\s*\]\s*\r?\n?)+",
    re.IGNORECASE,
)
SUBAGENT_SYS_PREFIX_RE = re.compile(
    r"(?:^|\bcontent=)\s*\[GODKEY-SUBAGENT-ROLE:\s*(worker|reviewer|explorer)\s*\]",
    re.IGNORECASE,
)
EXECUTION_MODE_RE = re.compile(
    r"^ {0,3}<!--\s*godkey-execution-mode:\s*(orchestrator|single)\s*-->\s*$",
    re.IGNORECASE,
)
LEAD_OWNED_RE = re.compile(
    r"^ {0,3}<!--\s*godkey-lead-owned:\s*([^>]+?)\s*-->\s*$",
    re.IGNORECASE,
)
FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
SKILL_MD_RE = re.compile(r"(?:^|/)godkey[-_]?skill/(?:(?:zh|en)/)?skill\.md$", re.IGNORECASE)
STANDARDS_DIR_RE = re.compile(r"(?:^|/)06-(?:standards|开发规范)(?:/|$)", re.IGNORECASE)
LEADING_DOT_SLASH_RE = re.compile(r"^(?:\./|/)+")
_HOME_PREFIX_RE = re.compile(r"^(?:~|\$HOME|\$\{HOME\}|(?i:%USERPROFILE%))/(.*)$")
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:/")
_SAFE_HOME_REL_RE = re.compile(r"^[A-Za-z0-9_./ -]+$")
_PROMPT_DECLARED_ROLE_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:[*_`]{1,3})?(?:角色|Role)(?:[*_`]{1,3})?\s*[:：]\s*(?:[*_`]{1,3})?\s*(.+?)\s*$",
    re.IGNORECASE,
)
_PROMPT_CODING_HEADLINE_ASCII_RE = re.compile(
    r"^\s*(?:please\s+)?(?:implement|fix|refactor|build|add|create|modify|update|migrate)\b",
    re.IGNORECASE,
)
_PROMPT_CODING_HEADLINE_ZH_RE = re.compile(
    r"^\s*(?:请(?:你|帮我)?|帮我)?(?:施工|修复|实现|重构|新增|改造|优化|开发|修改|补齐|迁移)"
)
_PROMPT_WRITE_HEADLINE_ASCII_RE = re.compile(r"^\s*(?:please\s+)?write\b", re.IGNORECASE)
_PROMPT_WRITE_HEADLINE_ZH_RE = re.compile(r"^\s*(?:请(?:你|帮我)?|帮我)?编写")
_PROMPT_HEADING_PREFIX_RE = re.compile(r"^\s*(?:#{1,6}\s+|[-*+]\s+)+")
_PROMPT_HARD_NOEDIT_MARKER_RE = re.compile(
    r"(?:严禁修改|禁止修改|不要修改|不得修改|代码(?:已)?冻结|(?<![a-z0-9])(?:code\s+freez(?:e|ing)|code\s+frozen|zero\s+edits|do\s+not\s+(?:edit|modify)|without\s+modifying)(?![a-z0-9]))",
    re.IGNORECASE,
)
_PROMPT_READONLY_MARKER_RE = re.compile(
    r"(?:只读|严禁修改|禁止修改|不要修改|不得修改|代码(?:已)?冻结|(?<![a-z0-9])(?:read[- ]only|code\s+freez(?:e|ing)|code\s+frozen|zero\s+edits|do\s+not\s+(?:edit|modify)|without\s+modifying)(?![a-z0-9]))",
    re.IGNORECASE,
)
_READONLY_ROLE_RE = re.compile(r"(?:只读|(?<![a-z0-9])read[- ]only(?![a-z0-9]))", re.IGNORECASE)
_SYSTEM_REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.IGNORECASE | re.DOTALL)
_GIT_SECTION_RE = re.compile(r"^\s*\[\s*([^\s\]\"]+)(?:\s+\"[^\"]*\")?\s*\]")
_GIT_KV_RE = re.compile(r"^\s*([A-Za-z0-9_-]+)\s*=\s*(.*)$")
_POSIX_UNSAFE_DQUOTE_CHARS: Set[str] = set('$`"\\')
_WIN_CMD_META_CHARS: Set[str] = set(" \t&()^|<>!;")
_CROSS_OS_UNSAFE_CHARS: Set[str] = set("$`%^'\"\\")
_SAFE_POSIX_UNQUOTED_RE = re.compile(r"^[A-Za-z0-9_./:-]+$")
_ENV_VAR_PREFIX_RE = re.compile(r"^(\$(?:[A-Za-z_][A-Za-z0-9_]*|\{[A-Za-z_][A-Za-z0-9_]*[^}]*\})/)")
_WIN_ENV_PREFIX_RE = re.compile(r"^%([A-Za-z_][A-Za-z0-9_]*)%/(.*)$")

SKIP_SUBAGENT_TYPES: Set[str] = {"browser", "image-generator"}
READ_TOOL_NAMES: Set[str] = {"read_file", "view_file", "read"}
WRITE_TOOL_NAMES: Set[str] = {
    "edit_file",
    "write_file",
    "write_to_file",
    "edit",
    "write",
    "multiedit",
    "notebookedit",
    "replace_file_content",
    "multi_replace_file_content",
}
SUBAGENT_TOOL_NAMES: Set[str] = {"invoke_subagent", "agent", "task"}
SHELL_TOOL_NAMES: Set[str] = {"run_command", "bash", "execute_command", "shell", "terminal"}

_NON_EXEC_SHELL_CMDS: Set[str] = {
    "echo",
    "printf",
    "write-host",
    "write-output",
    "grep",
    "egrep",
    "fgrep",
    "rg",
    "findstr",
    "select-string",
    "git",
    "cat",
    "type",
    "head",
    "tail",
    "sed",
    "awk",
}
_LINE_CONTINUATION_RE = re.compile(r"(?:\\|`)\r?\n")
_WIN_TRAILING_BS_CLOSE_RE = re.compile(r"^\s*(?:$|&&|\|\||[;|\r\n])")
_PY_INTERP_BASENAME_RE = re.compile(r"^py(?:thon\d*(?:\.\d+)*)?(?:\.exe)?$", re.IGNORECASE)
_PY_INLINE_EXEC_RE = re.compile(
    r"(?:\b(?:runpy|subprocess|exec|cmd_archive)\b|os\.(?:system|popen|exec\w*|spawn\w*)|(?:import|from)\s+godkey_gate)",
    re.IGNORECASE,
)
_VAR_ASSIGN_RE = re.compile(r"^(?:(?:export|set|local)\s+)?(?:\$)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$", re.IGNORECASE)
_VAR_REF_RE = re.compile(r"^(?:\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)|%([A-Za-z_][A-Za-z0-9_]*)%)$")
_HEREDOC_PY_RE = re.compile(r"\b(?:py(?:thon\d*(?:\.\d+)*)?(?:\.exe)?)\b[^\r\n]*<<", re.IGNORECASE)
_SHELL_WRAPPER_FLAGS: Dict[str, Set[str]] = {
    "sh": {"-c", "-lc"},
    "bash": {"-c", "-lc"},
    "zsh": {"-c", "-lc"},
    "dash": {"-c", "-lc"},
    "ksh": {"-c", "-lc"},
    "cmd": {"/c"},
    "cmd.exe": {"/c"},
    "pwsh": {"-c", "-command"},
    "pwsh.exe": {"-c", "-command"},
    "powershell": {"-c", "-command"},
    "powershell.exe": {"-c", "-command"},
}
_INLINE_CMD_ARCHIVE_RE = re.compile(
    r"""(?:['"]archive['"]|\bcmd_archive\b|godkey_gate(?:\.py)?(?:\s*["'])?\s+["']?archive(?:\b|['"\s]|$))""",
    re.IGNORECASE,
)

DOC_ONLY_EXTS: Set[str] = {".md", ".markdown", ".txt", ".rst", ".adoc", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf"}
ROOT_DOC_STATIC_PREFIXES: Tuple[str, ...] = (
    "01-product",
    "02-user-guide",
    "03-architecture",
    "04-feature-design",
    "05-database",
    "06-standards",
    "07-deployment",
    "08-assets",
    "01-project-overview.md",
    "02-architecture-and-design.md",
    "03-standards.md",
    "01-产品介绍",
    "02-使用指南",
    "03-系统架构",
    "04-功能设计",
    "05-数据库",
    "06-开发规范",
    "07-部署运维",
    "08-资源文件",
    "01-项目说明.md",
    "02-架构与设计.md",
    "03-开发规范.md",
)
GENERIC_AGENT_TYPES: Set[str] = {"", "general-purpose", "general", "default", "self"}
READONLY_AGENT_TYPES: Set[str] = {"explore", "explorer", "plan"}

# Word-boundary regexes prevent substring accidents (e.g. simple->impl, device->dev, prefix->fix)
# High-priority explicit auditor/reviewer identities (checked before worker terms so roles like "Blind Review & Test Verifier" stay reviewer,
# while domain+worker roles like "Audit Log Worker" or "Code Review Module Developer" remain worker)
_EXPLICIT_REVIEW_ROLE_ASCII_RE = re.compile(
    r"(?<![a-z0-9])(?:"
    r"blind(?:\s+(?:code\s+)?(?:review(?:er)?|verif(?:ier|ication)))?|"
    r"(?:code|pr|diff)[- ]reviewer|"
    r"reviewer|verifier|auditor"
    r")(?![a-z0-9])",
    re.IGNORECASE,
)
_EXPLICIT_REVIEW_ROLE_ZH_KW: Tuple[str, ...] = ("盲审", "盲验", "盲审员", "审查员", "验收员")

_REVIEW_ROLE_ASCII_RE = re.compile(
    r"(?<![a-z0-9])(?:"
    r"blind(?:\s+(?:code\s+)?(?:review(?:er)?|verif(?:ier|ication)))?|"
    r"reviewer|"
    r"(?:code|pr|diff)[- ]review(?:er)?|"
    r"review[- ]agent|"
    r"security[- ]audit(?:or)?|"
    r"audit(?:or)?|"
    r"verifier"
    r")(?![a-z0-9])",
    re.IGNORECASE,
)
_REVIEW_ROLE_ZH_KW: Tuple[str, ...] = (
    "盲审",
    "盲验",
    "审查员",
    "盲审员",
    "验收员",
    "代码审查",
    "独立审查",
    "独立验收",
    "只读验收",
    "审查",
    "审阅",
    "验收",
)

_RESEARCH_REVIEW_ASCII_RE = re.compile(
    r"(?<![a-z0-9])(?:blind|review(?:er)?|audit(?:or)?|verif(?:y|ier|ication)?)(?![a-z0-9])",
    re.IGNORECASE,
)
_RESEARCH_REVIEW_ZH_KW: Tuple[str, ...] = ("盲审", "盲验", "审查", "验收", "审阅")

_EXPLORER_ROLE_ASCII_RE = re.compile(
    r"(?<![a-z0-9])(?:explore|explorer|plan|planner|recon|research|researcher)(?![a-z0-9])",
    re.IGNORECASE,
)
_EXPLORER_ROLE_ZH_KW: Tuple[str, ...] = ("摸底", "探索", "调研", "侦察")

_WORKER_AGENT_NOUN_ASCII_RE = re.compile(
    r"(?<![a-z0-9])(?:worker|developer|engineer|implementer|coder|programmer|builder|fixer|author|dev|impl|refactorer)(?![a-z0-9])",
    re.IGNORECASE,
)
_WORKER_AGENT_NOUN_ZH_KW: Tuple[str, ...] = ("施工员", "施工者", "工程师", "开发者", "开发员", "研发", "施工")
_ACTION_WORKER_ASCII_RE = re.compile(
    r"(?<![a-z0-9])(?:implement|fix|refactor(?:ing)?|build|add|update|create|migrate)(?![a-z0-9])",
    re.IGNORECASE,
)
_ACTION_WORKER_ZH_KW: Tuple[str, ...] = ("开发", "实现", "修复", "重构", "改造", "新增", "编写")
_TEST_WORKER_ASCII_RE = re.compile(r"(?<![a-z0-9])tester(?![a-z0-9])", re.IGNORECASE)
_TEST_WORKER_ZH_KW: Tuple[str, ...] = ("测试",)
_REVIEWER_AGENT_NOUN_ASCII_RE = re.compile(r"(?<![a-z0-9])(?:reviewer|verifier|auditor|review[- ]agent)(?![a-z0-9])", re.IGNORECASE)
_REVIEWER_AGENT_NOUN_ZH_KW: Tuple[str, ...] = ("盲审员", "审查员", "验收员", "盲验员")

_PROMPT_WORKER_INTRO_ASCII_RE = re.compile(
    r"(?<![a-z0-9])(?:you\s+are|act\s+as)\s+(?:(?:an?|the)\s+)?(?:[a-z0-9_-]+\s+){0,5}?(?:worker|developer|engineer|implementer|coder|programmer)(?![a-z0-9])",
    re.IGNORECASE,
)
_PROMPT_WORKER_INTRO_ZH_RE = re.compile(r"(?:你是|作为)[^\n，,。.;；]{0,20}(?:施工|开发|工程师|研发|实现)")

# High-precision prompt-head patterns for generic types when Role is empty/unmatched
_PROMPT_BLIND_REVIEW_ASCII_RE = re.compile(
    r"(?<![a-z0-9])(?:"
    r"blind\s+(?:code\s+)?(?:review(?:er)?|verif(?:ier|ication))|"
    r"independent\s+(?:read[- ]only\s+)?(?:blind\s+)?(?:code\s+)?(?:review(?:er)?|verif(?:ier|ication))|"
    r"read[- ]only\s+(?:independent\s+)?(?:blind\s+)?(?:code\s+)?(?:review(?:er)?|verif(?:ier|ication))|"
    r"independent\s+read[- ]only\s+audit(?:or)?"
    r")(?![a-z0-9])",
    re.IGNORECASE,
)
_PROMPT_BLIND_REVIEW_ZH_RE = re.compile(
    r"盲审|盲验|独立(?:代码)?审查|独立验收(?:员)?|代码(?:已)?冻结|只读[^\n]{0,16}(?:审查|评审|验收)|(?:审查|评审|验收)[^\n]{0,12}只读"
)
_PROMPT_READONLY_EXPLORE_ASCII_RE = re.compile(
    r"(?<![a-z0-9])read[- ]only\s+(?:codebase\s+|source\s+)?(?:recon|explor(?:e|er|ation))(?![a-z0-9])",
    re.IGNORECASE,
)
_PROMPT_READONLY_EXPLORE_ZH_RE = re.compile(r"只读[^\n]{0,12}(?:摸底|探索|调研|侦察)")


@dataclass
class TranscriptState:
    readable: bool = False
    last_checkpoint_line: int = 0
    last_checkpoint_id: str = ""
    compaction_count: int = 0
    subagent_role: Optional[str] = None
    has_read_skill: bool = False
    has_read_standards: bool = False
    read_file_keys: Set[str] = field(default_factory=set)
    has_written_file: bool = False
    recovery_injected: bool = False


@dataclass
class ActivePackageContext:
    active_packages: List[Path] = field(default_factory=list)
    orchestrator_packages: List[str] = field(default_factory=list)
    lead_owned_paths: Set[str] = field(default_factory=set)
    standards_paths: List[str] = field(default_factory=list)
    required_standards_by_role: Dict[str, List[Tuple[str, str]]] = field(default_factory=dict)
    missing_required_standards: List[str] = field(default_factory=list)


def _is_int_strict(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _unwrap_transcript_arg_str(raw: object) -> str:
    """Unwrap double-JSON-encoded string args found in Antigravity transcripts only."""
    if raw is None:
        return ""
    text = str(raw).strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        try:
            decoded = json.loads(text)
            if isinstance(decoded, str):
                return decoded
        except json.JSONDecodeError:
            pass
    return text


def _norm_posix(path_str: str) -> str:
    return path_str.replace("\\", "/").strip()


def validate_orchestration_config(
    raw_orch: object,
    cfg_path: Path,
    error_cls: Type[Exception],
) -> Dict[str, Any]:
    """Validate optional `orchestration` object in `.godkey.json`."""
    if raw_orch is None:
        return dict(DEFAULT_ORCHESTRATION)
    if not isinstance(raw_orch, dict):
        raise error_cls(f"Config field `orchestration` must be a JSON object: {cfg_path}")

    unknown = sorted(set(raw_orch.keys()) - ALLOWED_ORCHESTRATION_KEYS)
    if unknown:
        raise error_cls(
            f"Config field `orchestration` has unknown key(s): {', '.join(unknown)}"
            f" (allowed: {', '.join(sorted(ALLOWED_ORCHESTRATION_KEYS))}): {cfg_path}"
        )

    result = dict(DEFAULT_ORCHESTRATION)
    if "mode" in raw_orch and raw_orch["mode"] is not None:
        mode = raw_orch["mode"]
        if not isinstance(mode, str) or mode not in VALID_ORCHESTRATION_MODES:
            raise error_cls(
                f"Invalid `orchestration.mode` (allowed: {', '.join(sorted(VALID_ORCHESTRATION_MODES))}): {cfg_path}"
            )
        result["mode"] = mode

    for int_key in ("autoTriggerFiles", "autoTriggerModules"):
        if int_key in raw_orch and raw_orch[int_key] is not None:
            val = raw_orch[int_key]
            if not _is_int_strict(val) or int(val) < 1:
                raise error_cls(f"Config field `orchestration.{int_key}` must be an integer >= 1: {cfg_path}")
            result[int_key] = int(val)

    if "allowExplorerRecon" in raw_orch and raw_orch["allowExplorerRecon"] is not None:
        val = raw_orch["allowExplorerRecon"]
        if not isinstance(val, bool):
            raise error_cls(f"Config field `orchestration.allowExplorerRecon` must be a boolean: {cfg_path}")
        result["allowExplorerRecon"] = val

    return result


def _validate_required_standards_list(
    raw_list: object,
    field_label: str,
    cfg_path: Path,
    error_cls: Type[Exception],
) -> List[str]:
    if not isinstance(raw_list, list):
        raise error_cls(f"Config field `{field_label}` must be a list of relative path strings: {cfg_path}")
    out: List[str] = []
    seen: Set[str] = set()
    for item in raw_list:
        if not isinstance(item, str) or not item.strip():
            raise error_cls(f"Config field `{field_label}` contains an empty or non-string entry: {cfg_path}")
        raw_posix = _norm_posix(item)
        if raw_posix.startswith(("/", "~")) or _WIN_DRIVE_RE.match(raw_posix):
            raise error_cls(f"Config field `{field_label}` must use repo-relative paths (absolute path disallowed: `{item}`): {cfg_path}")
        cleaned = posixpath.normpath(LEADING_DOT_SLASH_RE.sub("", raw_posix))
        if not cleaned or cleaned == "." or cleaned == ".." or cleaned.startswith("../"):
            raise error_cls(f"Config field `{field_label}` contains an invalid escaping path `{item}`: {cfg_path}")
        low = cleaned.lower()
        if low not in seen:
            seen.add(low)
            out.append(cleaned)
    return out


def validate_guard_config(
    raw_guard: object,
    cfg_path: Path,
    error_cls: Type[Exception],
) -> Dict[str, Any]:
    """Validate optional `guard` object in `.godkey.json`."""
    if raw_guard is None:
        return dict(DEFAULT_GUARD)
    if not isinstance(raw_guard, dict):
        raise error_cls(f"Config field `guard` must be a JSON object: {cfg_path}")

    unknown = sorted(set(raw_guard.keys()) - ALLOWED_GUARD_KEYS)
    if unknown:
        raise error_cls(
            f"Config field `guard` has unknown key(s): {', '.join(unknown)}"
            f" (allowed: {', '.join(sorted(ALLOWED_GUARD_KEYS))}): {cfg_path}"
        )

    result: Dict[str, Any] = dict(DEFAULT_GUARD)
    for key in ("requireSkillRead", "injectSubagentProtocol", "enforceCompactionRecovery", "requireArchiveApproval"):
        if key in raw_guard and raw_guard[key] is not None:
            val = raw_guard[key]
            if not isinstance(val, bool):
                raise error_cls(f"Config field `guard.{key}` must be a boolean: {cfg_path}")
            result[key] = val

    if "blockLeadSourceEdits" in raw_guard and raw_guard["blockLeadSourceEdits"] is not None:
        val = raw_guard["blockLeadSourceEdits"]
        if isinstance(val, bool):
            result["blockLeadSourceEdits"] = val
        elif isinstance(val, str) and val.strip().lower() == "orchestrator":
            result["blockLeadSourceEdits"] = "orchestrator"
        else:
            raise error_cls(
                f"Config field `guard.blockLeadSourceEdits` must be a boolean or \"orchestrator\": {cfg_path}"
            )

    if "requiredStandards" in raw_guard and raw_guard["requiredStandards"] is not None:
        raw_req = raw_guard["requiredStandards"]
        normalized_req: Dict[str, List[str]] = {r: [] for r in sorted(ALLOWED_REQUIRED_STANDARDS_ROLES)}
        if isinstance(raw_req, list):
            normalized_req["always"] = _validate_required_standards_list(
                raw_req, "guard.requiredStandards", cfg_path, error_cls
            )
        elif isinstance(raw_req, dict):
            unknown_roles = sorted(set(raw_req.keys()) - ALLOWED_REQUIRED_STANDARDS_ROLES)
            if unknown_roles:
                raise error_cls(
                    f"Config field `guard.requiredStandards` has unknown role key(s): {', '.join(unknown_roles)}"
                    f" (allowed: {', '.join(sorted(ALLOWED_REQUIRED_STANDARDS_ROLES))}): {cfg_path}"
                )
            for rkey in sorted(ALLOWED_REQUIRED_STANDARDS_ROLES):
                if rkey in raw_req and raw_req[rkey] is not None:
                    normalized_req[rkey] = _validate_required_standards_list(
                        raw_req[rkey], f"guard.requiredStandards.{rkey}", cfg_path, error_cls
                    )
        else:
            raise error_cls(
                f"Config field `guard.requiredStandards` must be a list of paths or a role-keyed object: {cfg_path}"
            )
        result["requiredStandards"] = normalized_req if any(normalized_req.values()) else None
    return result


def resolve_required_standards(
    raw_req: Optional[Dict[str, List[str]]],
    project_root: Path,
    doc_root: Optional[Path],
) -> Tuple[Dict[str, List[Tuple[str, str]]], List[str]]:
    """Resolve configured `guard.requiredStandards` into deduplicated `(display_rel, path_key)` per role plus missing entries."""
    if not raw_req or not isinstance(raw_req, dict):
        return {}, []

    try:
        proj_res = project_root.resolve()
    except OSError:
        proj_res = project_root

    resolved_cache: Dict[str, Optional[Tuple[str, str]]] = {}
    missing_list: List[str] = []
    missing_seen: Set[str] = set()

    def _resolve_one(rel_item: str) -> Optional[Tuple[str, str]]:
        if rel_item in resolved_cache:
            return resolved_cache[rel_item]
        candidates: List[Path] = []
        if doc_root is not None:
            candidates.append(doc_root / rel_item)
        candidates.append(project_root / rel_item)
        for cand in candidates:
            try:
                res = cand.resolve()
            except OSError:
                continue
            rel_in_proj = _safe_relative_posix(res, proj_res)
            if rel_in_proj is not None and res.is_file():
                pair = (rel_in_proj, _path_key(res))
                resolved_cache[rel_item] = pair
                return pair
        resolved_cache[rel_item] = None
        if rel_item not in missing_seen:
            missing_seen.add(rel_item)
            missing_list.append(rel_item)
        return None

    always_items: List[Tuple[str, str]] = []
    for p in raw_req.get("always") or []:
        pair = _resolve_one(p)
        if pair is not None:
            always_items.append(pair)

    by_role: Dict[str, List[Tuple[str, str]]] = {}
    for role in ("lead", "worker", "reviewer", "explorer"):
        merged: List[Tuple[str, str]] = []
        seen_keys: Set[str] = set()
        for pair in always_items:
            if pair[1] not in seen_keys:
                seen_keys.add(pair[1])
                merged.append(pair)
        for p in raw_req.get(role) or []:
            pair = _resolve_one(p)
            if pair is not None and pair[1] not in seen_keys:
                seen_keys.add(pair[1])
                merged.append(pair)
        by_role[role] = merged

    generic_merged: List[Tuple[str, str]] = []
    generic_seen: Set[str] = set()
    for role in ("worker", "reviewer"):
        for pair in by_role.get(role, []):
            if pair[1] not in generic_seen:
                generic_seen.add(pair[1])
                generic_merged.append(pair)
    by_role["generic"] = generic_merged
    return by_role, missing_list


def format_orchestration_config_summary(
    cfg: Optional[Dict[str, Any]],
    *,
    project_root: Optional[Path] = None,
    doc_root: Optional[Path] = None,
) -> List[str]:
    """Format orchestration and guard summary lines for `audit` output."""
    if not cfg:
        return []
    orch = cfg.get("orchestration") or DEFAULT_ORCHESTRATION
    guard = cfg.get("guard") or DEFAULT_GUARD
    lines: List[str] = ["\n--- Orchestration & Engine Guard (.godkey.json) ---"]
    lines.append(
        f"  orchestration: mode={orch.get('mode', DEFAULT_ORCHESTRATION['mode'])}, "
        f"autoTriggerFiles={orch.get('autoTriggerFiles', DEFAULT_ORCHESTRATION['autoTriggerFiles'])}, "
        f"autoTriggerModules={orch.get('autoTriggerModules', DEFAULT_ORCHESTRATION['autoTriggerModules'])}, "
        f"allowExplorerRecon={orch.get('allowExplorerRecon', True)}"
    )
    guard_parts: List[str] = []
    for k in ("enforceCompactionRecovery", "injectSubagentProtocol", "requireSkillRead", "requireArchiveApproval"):
        if guard.get(k, DEFAULT_GUARD[k]):
            guard_parts.append(k)
    ble = guard.get("blockLeadSourceEdits", False)
    if ble is True:
        guard_parts.append("blockLeadSourceEdits=true")
    elif ble == "orchestrator":
        guard_parts.append("blockLeadSourceEdits=orchestrator")
    req_std = guard.get("requiredStandards")
    if isinstance(req_std, dict) and any(req_std.values()):
        role_desc = [f"{r}:{len(req_std[r])}" for r in ("always", "lead", "worker", "reviewer", "explorer") if req_std.get(r)]
        guard_parts.append(f"requiredStandards({', '.join(role_desc)})")
    lines.append(f"  guard: {', '.join(guard_parts) if guard_parts else '(all disabled)'}")
    if isinstance(req_std, dict) and project_root is not None:
        _, missing_std = resolve_required_standards(req_std, project_root, doc_root)
        if missing_std:
            lines.append(
                f"  WARNING: guard.requiredStandards contains missing file(s) (skipped to avoid deadlock; verify paths): {', '.join(missing_std)}"
            )
    if guard.get("requireArchiveApproval", False) and project_root is not None:
        stale_hooks = _find_stale_archive_approval_hooks(project_root)
        if stale_hooks:
            lines.append(
                f"  WARNING: guard.requireArchiveApproval is enabled, but installed hook(s) lack the shell matcher ({', '.join(stale_hooks)}); "
                "re-run `godkey_gate.py install-harness-hooks` to activate it."
            )
    return lines


def _matcher_has_tool(matcher: object, tool_name: str) -> bool:
    if not isinstance(matcher, str) or not matcher.strip():
        return False
    return tool_name in {part.strip() for part in matcher.split("|") if part.strip()}


def _find_stale_archive_approval_hooks(project_root: Path) -> List[str]:
    """Structurally parse installed hook configs and check whether godkey-guard's PreToolUse matcher includes the shell tool."""
    stale: List[str] = []
    agy_hooks = project_root / ".agents" / "hooks.json"
    if agy_hooks.is_file():
        try:
            agy_obj = json.loads(agy_hooks.read_text(encoding="utf-8", errors="replace"))
            if isinstance(agy_obj, dict) and isinstance(agy_obj.get(ANTIGRAVITY_HOOK_KEY), dict):
                pre_entries = agy_obj[ANTIGRAVITY_HOOK_KEY].get("PreToolUse")
                if isinstance(pre_entries, list) and not any(
                    isinstance(e, dict) and _matcher_has_tool(e.get("matcher"), "run_command") for e in pre_entries
                ):
                    stale.append(".agents/hooks.json")
        except (OSError, json.JSONDecodeError):
            pass

    cl_hooks = project_root / ".claude" / "settings.json"
    if cl_hooks.is_file():
        try:
            cl_obj = json.loads(cl_hooks.read_text(encoding="utf-8", errors="replace"))
            hooks_root = cl_obj.get("hooks") if isinstance(cl_obj, dict) else None
            pre_entries = hooks_root.get("PreToolUse") if isinstance(hooks_root, dict) else None
            if isinstance(pre_entries, list):
                gk_entries = [
                    e
                    for e in pre_entries
                    if isinstance(e, dict)
                    and isinstance(e.get("hooks"), list)
                    and any(_is_claude_godkey_handler(h) for h in e["hooks"])
                ]
                if gk_entries and not any(_matcher_has_tool(e.get("matcher"), "Bash") for e in gk_entries):
                    stale.append(".claude/settings.json")
        except (OSError, json.JSONDecodeError):
            pass
    return stale


def _extract_tool_calls(obj: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    calls: List[Tuple[str, Dict[str, Any]]] = []
    raw_tcs = obj.get("tool_calls") if isinstance(obj.get("tool_calls"), list) else obj.get("toolCalls")
    if isinstance(raw_tcs, list):
        for tc in raw_tcs:
            if isinstance(tc, dict) and isinstance(tc.get("name"), str):
                args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
                calls.append((tc["name"], args))

    msg = obj.get("message")
    if isinstance(msg, dict):
        content = msg.get("content")
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "tool_use" and isinstance(item.get("name"), str):
                    inp = item.get("input") if isinstance(item.get("input"), dict) else {}
                    calls.append((item["name"], inp))
    return calls


def _extract_text_fragments(obj: Dict[str, Any]) -> str:
    parts: List[str] = []
    for key in ("content", "response", "text", "systemMessage", "system_message"):
        val = obj.get(key)
        if isinstance(val, str):
            parts.append(val)
        elif isinstance(val, dict):
            nested = val.get("systemMessage") or val.get("system_message") or val.get("content")
            if isinstance(nested, str):
                parts.append(nested)
    msg = obj.get("message")
    if isinstance(msg, dict):
        c = msg.get("content")
        if isinstance(c, str):
            parts.append(c)
        elif isinstance(c, list):
            for item in c:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
    return "\n".join(parts)


def _is_compaction_event(obj: Dict[str, Any]) -> bool:
    if obj.get("type") == "CHECKPOINT":
        return True
    if obj.get("type") == "system" and obj.get("subtype") == "compact_boundary":
        return True
    if obj.get("isCompactSummary") is True:
        return True
    return False


def _resolve_read_target(
    path_str: str,
    project_root: Optional[Path],
    effective_cwd: Optional[Path] = None,
) -> Optional[Path]:
    raw = path_str.strip()
    if not raw:
        return None
    p = Path(raw).expanduser()
    if p.is_absolute():
        try:
            return p.resolve()
        except OSError:
            return None
    # Resolve relative paths against effective_cwd first, falling back to project_root for historical transcript entries
    bases: List[Path] = []
    if effective_cwd is not None:
        bases.append(effective_cwd)
    if project_root is not None and project_root not in bases:
        bases.append(project_root)
    first_resolved: Optional[Path] = None
    for base in bases:
        try:
            cand = (base / p).resolve()
        except OSError:
            continue
        if first_resolved is None:
            first_resolved = cand
        if cand.is_file():
            return cand
    return first_resolved


def _matches_skill_md(
    path_str: str,
    skill_root: Path,
    project_root: Optional[Path],
    effective_cwd: Optional[Path] = None,
) -> bool:
    resolved = _resolve_read_target(path_str, project_root, effective_cwd)
    if resolved is None or not resolved.is_file():
        return False
    expected = (skill_root / "SKILL.md").resolve()
    if _norm_posix(str(resolved)).lower() == _norm_posix(str(expected)).lower():
        return True
    for cand in (_norm_posix(path_str).lower(), _norm_posix(str(resolved)).lower()):
        if SKILL_MD_RE.search(cand):
            return True
    return False


def _matches_standards_path(
    path_str: str,
    doc_root: Optional[Path],
    project_root: Optional[Path],
    effective_cwd: Optional[Path] = None,
) -> bool:
    resolved = _resolve_read_target(path_str, project_root, effective_cwd)
    if resolved is None or not resolved.is_file():
        return False

    norm_candidates = [_norm_posix(path_str).lower(), _norm_posix(str(resolved)).lower()]
    fname = resolved.name.lower()
    if fname in {
        "agents.md",
        "claude.md",
        "gemini.md",
        "coding-standards.md",
        "03-standards.md",
        "代码规范.md",
        "03-开发规范.md",
    }:
        return True
    for norm in norm_candidates:
        if STANDARDS_DIR_RE.search(norm):
            return True
    if doc_root is not None:
        dr_norm = _norm_posix(str(doc_root.resolve())).lower()
        res_norm = _norm_posix(str(resolved)).lower()
        for sub in ("06-standards", "03-standards.md", "06-开发规范", "03-开发规范.md"):
            target = f"{dr_norm}/{sub}"
            if res_norm == target or res_norm.startswith(f"{target}/"):
                return True
    return False


def _detect_subagent_role_from_initial_record(obj: Dict[str, Any], text: str) -> Optional[str]:
    """Detect Antigravity subagent role only from initial SYSTEM_MESSAGE to avoid locking out user chats."""
    if obj.get("type") == "SYSTEM_MESSAGE" and obj.get("source") == "SYSTEM":
        m = SUBAGENT_SYS_PREFIX_RE.search(text)
        if m:
            return m.group(1).lower()
    return None


def _matches_explicit_review_role(text: str) -> bool:
    return bool(_EXPLICIT_REVIEW_ROLE_ASCII_RE.search(text)) or any(kw in text for kw in _EXPLICIT_REVIEW_ROLE_ZH_KW)


def _matches_review_role(text: str) -> bool:
    return bool(_REVIEW_ROLE_ASCII_RE.search(text)) or any(kw in text for kw in _REVIEW_ROLE_ZH_KW)


def _matches_research_review(text: str) -> bool:
    return bool(_RESEARCH_REVIEW_ASCII_RE.search(text)) or any(kw in text for kw in _RESEARCH_REVIEW_ZH_KW)


def _matches_explorer_role(text: str) -> bool:
    return bool(_EXPLORER_ROLE_ASCII_RE.search(text)) or any(kw in text for kw in _EXPLORER_ROLE_ZH_KW)


def _matches_worker_agent_noun(text: str) -> bool:
    return bool(_WORKER_AGENT_NOUN_ASCII_RE.search(text)) or any(kw in text for kw in _WORKER_AGENT_NOUN_ZH_KW)


def _matches_action_worker(text: str) -> bool:
    return bool(_ACTION_WORKER_ASCII_RE.search(text)) or any(kw in text for kw in _ACTION_WORKER_ZH_KW)


def _matches_test_worker_role(text: str) -> bool:
    return bool(_TEST_WORKER_ASCII_RE.search(text)) or any(kw in text for kw in _TEST_WORKER_ZH_KW)


def _matches_reviewer_agent_noun(text: str) -> bool:
    return bool(_REVIEWER_AGENT_NOUN_ASCII_RE.search(text)) or any(kw in text for kw in _REVIEWER_AGENT_NOUN_ZH_KW)


def _classify_identity_phrase(phrase: str, *, allow_bare_domain: bool = True) -> Optional[str]:
    """Classify an explicit role phrase with agent-role nouns decoupled from change verbs and bare domain names."""
    if not phrase:
        return None
    has_ro = bool(_READONLY_ROLE_RE.search(phrase))
    # 1) Read-only marker paired with review/explore terms -> read-only (allows `Read-Only Mode Worker` to fall through to step 2)
    if has_ro:
        if _matches_explicit_review_role(phrase) or _matches_review_role(phrase):
            return "reviewer"
        if _matches_explorer_role(phrase):
            return "explorer"
    # 2) Pure worker agent nouns take precedence over domain modifiers (e.g. Token Verifier Developer, Read-Only Mode Worker)
    if _matches_worker_agent_noun(phrase):
        return "worker"
    # 3) Explicit reviewer/auditor identities take precedence over change verbs & test terms (e.g. Refactor Code Reviewer)
    if _matches_explicit_review_role(phrase):
        return "reviewer"
    # 4) Change action verbs and tester identities (e.g. Fix audit log bug, Add billing plan)
    if _matches_action_worker(phrase) or _matches_test_worker_role(phrase):
        return "worker"
    # 5) Bare read-only / review / explore domain fallback (skipped on Role before checking Prompt declared Role)
    if allow_bare_domain:
        if has_ro:
            return "reviewer"
        if _matches_review_role(phrase):
            return "reviewer"
        if _matches_explorer_role(phrase):
            return "explorer"
    return None


def _matches_prompt_blind_review(text: str) -> bool:
    if _PROMPT_BLIND_REVIEW_ASCII_RE.search(text) or _PROMPT_BLIND_REVIEW_ZH_RE.search(text):
        return True
    # Order-independent rule: any review/audit verb or noun paired with a read-only/freeze constraint
    return _matches_research_review(text) and bool(_PROMPT_READONLY_MARKER_RE.search(text))


def _matches_prompt_readonly_explore(text: str) -> bool:
    return bool(_PROMPT_READONLY_EXPLORE_ASCII_RE.search(text)) or bool(_PROMPT_READONLY_EXPLORE_ZH_RE.search(text))


def _extract_prompt_declared_role(prompt: str) -> Optional[str]:
    """Extract explicit `Role: ...` / `角色：...` declaration from the first 3 non-empty lines (supports Markdown bullets/bold)."""
    seen = 0
    for line in prompt.splitlines():
        s = line.strip()
        if not s:
            continue
        seen += 1
        m = _PROMPT_DECLARED_ROLE_RE.match(s)
        if m:
            val = m.group(1).strip().strip("*_`").strip()
            if val:
                return val
        if seen >= 3:
            break
    return None


def _opening_prompt_lines(prompt: str, max_lines: int = 2, max_chars: int = 160) -> str:
    """Inspect only the first 1-2 identity lines so body references to blind review never misclassify Workers."""
    lines: List[str] = []
    for line in prompt.splitlines():
        s = line.strip()
        if not s:
            continue
        lines.append(s)
        if len(lines) >= max_lines:
            break
    return "\n".join(lines)[:max_chars]


def classify_subagent_role(role: str, type_name: str, prompt: str) -> str:
    """Classify subagent role using explicit TypeName, word-boundary Role, declared Role line, and opening identity sentence."""
    role_text = role.strip()
    type_low = type_name.strip().lower()
    decl_role = _extract_prompt_declared_role(prompt)
    opening = _opening_prompt_lines(prompt)

    if type_low in READONLY_AGENT_TYPES:
        return "explorer"
    if type_low == "research":
        if _matches_explicit_review_role(role_text) or _matches_review_role(role_text):
            return "reviewer"
        # Explicit Explorer role on `research` must not be flipped to reviewer by ordinary verbs like verify/review in the prompt
        if _matches_explorer_role(role_text):
            return "explorer"
        if decl_role:
            if _matches_explicit_review_role(decl_role) or _matches_review_role(decl_role):
                return "reviewer"
            if _matches_explorer_role(decl_role):
                return "explorer"
        head = f"{role_text}\n{opening}"
        if _matches_research_review(head):
            return "reviewer"
        return "explorer"
    if type_low not in GENERIC_AGENT_TYPES:
        inferred_type = _classify_identity_phrase(type_low, allow_bare_domain=True)
        if inferred_type is not None:
            return inferred_type

    inferred_role_strict = _classify_identity_phrase(role_text, allow_bare_domain=False)
    if inferred_role_strict is not None:
        return inferred_role_strict

    if type_low in GENERIC_AGENT_TYPES and decl_role:
        inferred_decl = _classify_identity_phrase(decl_role, allow_bare_domain=True)
        if inferred_decl is not None:
            return inferred_decl

    inferred_role_bare = _classify_identity_phrase(role_text, allow_bare_domain=True)
    if inferred_role_bare is not None:
        return inferred_role_bare

    if type_low in GENERIC_AGENT_TYPES:
        m_worker_intro = _PROMPT_WORKER_INTRO_ASCII_RE.search(opening) or _PROMPT_WORKER_INTRO_ZH_RE.search(opening)
        if m_worker_intro is not None:
            intro_span = m_worker_intro.group(0)
            if not _matches_reviewer_agent_noun(intro_span) and not _PROMPT_READONLY_MARKER_RE.search(intro_span):
                return "worker"
        first_line = opening.splitlines()[0] if opening else ""
        first_line_clean = _PROMPT_HEADING_PREFIX_RE.sub("", first_line).strip().strip("*_`").strip()
        if first_line_clean:
            if (
                _PROMPT_CODING_HEADLINE_ASCII_RE.match(first_line_clean)
                or _PROMPT_CODING_HEADLINE_ZH_RE.match(first_line_clean)
            ) and not _PROMPT_HARD_NOEDIT_MARKER_RE.search(first_line_clean):
                return "worker"
            if (
                _PROMPT_WRITE_HEADLINE_ASCII_RE.match(first_line_clean)
                or _PROMPT_WRITE_HEADLINE_ZH_RE.match(first_line_clean)
            ) and not _PROMPT_READONLY_MARKER_RE.search(first_line_clean):
                return "worker"
        if _matches_prompt_blind_review(opening):
            return "reviewer"
        if _matches_prompt_readonly_explore(opening):
            return "explorer"
    return "worker"


def inspect_transcript(
    transcript_path: Optional[Path],
    skill_root: Path,
    doc_root: Optional[Path] = None,
    project_root: Optional[Path] = None,
    effective_cwd: Optional[Path] = None,
    infer_claude_subagent_role: bool = False,
) -> TranscriptState:
    """Single-pass streaming scan of session JSONL for compaction boundaries, subagent role, and read/write actions."""
    state = TranscriptState()
    if transcript_path is None or not transcript_path.is_file():
        return state

    try:
        fh = transcript_path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return state

    state.readable = True
    recovery_tag = ""
    non_empty_seen = 0
    seen_non_system_turn = False
    last_was_compact_boundary = False

    with fh:
        for idx, raw in enumerate(fh, 1):
            s = raw.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue

            non_empty_seen += 1
            rec_type = str(obj.get("type") or "")
            is_meta = obj.get("isMeta") is True
            text = _extract_text_fragments(obj)

            # Check initial SYSTEM_MESSAGEs or Claude generic subagent first real user brief (skipping isMeta / <system-reminder>)
            if state.subagent_role is None and not seen_non_system_turn and non_empty_seen <= 20:
                detected = _detect_subagent_role_from_initial_record(obj, text)
                if detected:
                    state.subagent_role = detected
                elif infer_claude_subagent_role and rec_type == "user" and not is_meta:
                    clean_user_text = _SYSTEM_REMINDER_RE.sub("", text).strip()
                    if clean_user_text:
                        inferred = classify_subagent_role("", "general-purpose", clean_user_text)
                        if inferred in ("reviewer", "explorer"):
                            state.subagent_role = inferred
                        seen_non_system_turn = True
            if not is_meta and rec_type in {"USER_INPUT", "PLANNER_RESPONSE", "assistant"}:
                seen_non_system_turn = True
            elif not is_meta and rec_type == "user" and not infer_claude_subagent_role:
                seen_non_system_turn = True

            if _is_compaction_event(obj):
                is_boundary = obj.get("type") == "system" and obj.get("subtype") == "compact_boundary"
                is_summary = (obj.get("isCompactSummary") is True) and not is_boundary
                # Claude Code writes paired compact_boundary + isCompactSummary records for one compaction; count once
                if is_summary and last_was_compact_boundary:
                    last_was_compact_boundary = False
                else:
                    state.compaction_count += 1
                    last_was_compact_boundary = is_boundary
                state.last_checkpoint_line = idx
                step_idx = obj.get("step_index")
                if not _is_int_strict(step_idx):
                    step_idx = obj.get("stepIndex")
                state.last_checkpoint_id = f"step-{step_idx}" if _is_int_strict(step_idx) else f"line-{idx}"
                recovery_tag = f"[GODKEY-COMPACT-RECOVERY:{state.last_checkpoint_id}]"
                state.has_read_skill = False
                state.has_read_standards = False
                state.read_file_keys.clear()
                state.recovery_injected = False
                # Preserve session-level state.has_written_file so post-compaction Stop still gates pre-compaction edits
                continue

            if not is_meta and rec_type in {"USER_INPUT", "PLANNER_RESPONSE", "assistant", "user"}:
                last_was_compact_boundary = False

            if recovery_tag and recovery_tag in text:
                state.recovery_injected = True

            for tool_name, tool_args in _extract_tool_calls(obj):
                tlow = tool_name.lower()
                if tlow in READ_TOOL_NAMES:
                    p_str = ""
                    for arg_k in ("Path", "file_path", "AbsolutePath", "path"):
                        cand = _unwrap_transcript_arg_str(tool_args.get(arg_k))
                        if cand:
                            p_str = cand
                            break
                    resolved_read = _resolve_read_target(p_str, project_root, effective_cwd)
                    if resolved_read is not None and resolved_read.is_file():
                        state.read_file_keys.add(_path_key(resolved_read))
                    if _matches_skill_md(p_str, skill_root, project_root, effective_cwd):
                        state.has_read_skill = True
                    if _matches_standards_path(p_str, doc_root, project_root, effective_cwd):
                        state.has_read_standards = True
                elif tlow in WRITE_TOOL_NAMES:
                    state.has_written_file = True
                elif tlow in SUBAGENT_TOOL_NAMES:
                    # In Orchestration Mode, Lead delegating to a coding Worker counts as a mutating turn for Stop gate
                    sub_type = _unwrap_transcript_arg_str(tool_args.get("TypeName") or tool_args.get("subagent_type"))
                    if sub_type.lower() not in SKIP_SUBAGENT_TYPES:
                        sub_role = _unwrap_transcript_arg_str(tool_args.get("Role") or tool_args.get("description"))
                        sub_prompt = _unwrap_transcript_arg_str(tool_args.get("Prompt") or tool_args.get("prompt"))
                        if classify_subagent_role(sub_role, sub_type, sub_prompt) == "worker":
                            state.has_written_file = True

    return state


def _iter_non_fenced_lines(content: str) -> List[str]:
    """Skip CommonMark fenced code blocks (matching fence char and length so nested fences never close early)."""
    out: List[str] = []
    fence_char: Optional[str] = None
    fence_len = 0
    for line in content.splitlines():
        if fence_char is None:
            m = FENCE_OPEN_RE.match(line)
            if m:
                marker, info = m.group(1), m.group(2)
                if marker[0] == "`" and "`" in info:
                    out.append(line)
                    continue
                fence_char = marker[0]
                fence_len = len(marker)
                continue
            out.append(line)
        else:
            # CommonMark closing fence allows only 0-3 leading spaces (excludes 4-space indented code blocks & tabs)
            leading_spaces = len(line) - len(line.lstrip(" "))
            if leading_spaces <= 3 and not line.startswith("\t"):
                stripped = line.strip()
                if stripped and len(stripped) >= fence_len and set(stripped) == {fence_char}:
                    fence_char = None
                    fence_len = 0
    return out


def inspect_active_packages(
    project_root: Path,
    doc_root: Path,
    cfg: Dict[str, Any],
    active_state_dir: str,
    block_lead_globally: bool = False,
) -> ActivePackageContext:
    """Inspect active change packages for orchestrator mode markers, lead-owned merge paths, and standards paths."""
    ctx = ActivePackageContext()
    changes_root = doc_root / cfg["changesDir"]
    active_dir = changes_root / active_state_dir
    if active_dir.is_dir():
        try:
            entries = sorted(active_dir.iterdir(), key=lambda p: p.name)
        except OSError:
            entries = []
        for pkg in entries:
            if not pkg.is_dir() or pkg.name.startswith("."):
                continue
            ctx.active_packages.append(pkg)
            plan_file = pkg / "01-plan.md"
            if not plan_file.is_file():
                plan_file = pkg / "01-方案.md"
            if not plan_file.is_file():
                continue
            try:
                content = plan_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            modes: List[str] = []
            pkg_owned: List[str] = []
            for line in _iter_non_fenced_lines(content):
                m_mode = EXECUTION_MODE_RE.match(line)
                if m_mode:
                    modes.append(m_mode.group(1).lower())
                m_owned = LEAD_OWNED_RE.match(line)
                if m_owned:
                    for part in m_owned.group(1).split(","):
                        raw_clean = LEADING_DOT_SLASH_RE.sub("", _norm_posix(part))
                        if not raw_clean:
                            continue
                        cleaned = posixpath.normpath(raw_clean)
                        if cleaned and cleaned != "." and not cleaned.startswith("../"):
                            pkg_owned.append(cleaned.lower())

            is_orch = bool(modes and modes[-1] == "orchestrator")
            if is_orch:
                ctx.orchestrator_packages.append(pkg.name)
            if is_orch or block_lead_globally:
                ctx.lead_owned_paths.update(pkg_owned)

    for rel_cand in ("06-standards", "03-standards.md", "06-开发规范", "03-开发规范.md"):
        cand = doc_root / rel_cand
        if cand.exists():
            rel_std = _safe_relative_posix(cand.resolve(), project_root.resolve())
            ctx.standards_paths.append(rel_std if rel_std is not None else str(cand))

    guard_cfg = cfg.get("guard") or DEFAULT_GUARD
    req_std_cfg = guard_cfg.get("requiredStandards")
    if isinstance(req_std_cfg, dict):
        by_role, missing_std = resolve_required_standards(req_std_cfg, project_root, doc_root)
        ctx.required_standards_by_role = by_role
        ctx.missing_required_standards = missing_std
    return ctx


def _path_key(p: Path) -> str:
    """Normalize a path to a lowercase slash-free POSIX key for case-insensitive Windows/macOS matching."""
    return _norm_posix(str(p)).lower().rstrip("/")


def _safe_relative_posix(
    child: Path,
    parent: Path,
    *,
    case_insensitive: Optional[bool] = None,
) -> Optional[str]:
    """Return child relative to parent as POSIX path, supporting case-insensitive prefix matching on Windows/macOS."""
    try:
        return child.relative_to(parent).as_posix()
    except ValueError:
        pass
    use_ci = (os.name == "nt" or sys.platform == "darwin") if case_insensitive is None else case_insensitive
    if not use_ci:
        return None
    child_posix = _norm_posix(str(child)).rstrip("/")
    parent_posix = _norm_posix(str(parent)).rstrip("/")
    child_low = child_posix.lower()
    parent_low = parent_posix.lower()
    if child_low == parent_low:
        return ""
    if child_low.startswith(f"{parent_low}/"):
        return child_posix[len(parent_posix) + 1 :]
    return None


def _resolve_effective_cwd(payload: Dict[str, Any], project_root: Path) -> Path:
    raw = payload.get("cwd")
    if isinstance(raw, str) and raw.strip():
        try:
            p = Path(raw.strip()).expanduser().resolve()
            if p.is_dir():
                return p
        except OSError:
            pass
    return project_root.resolve()


def _resolve_target_in_repo(
    target_path_str: str,
    project_root: Path,
    effective_cwd: Optional[Path] = None,
) -> Tuple[Optional[Path], Optional[str]]:
    cleaned = target_path_str.strip()
    if not cleaned:
        return None, None
    p = Path(cleaned).expanduser()
    base_dir = effective_cwd if effective_cwd is not None else project_root
    try:
        resolved = (base_dir / p).resolve() if not p.is_absolute() else p.resolve()
        proj_resolved = project_root.resolve()
    except OSError:
        return None, None
    rel_posix = _safe_relative_posix(resolved, proj_resolved)
    return resolved, rel_posix


def _lexical_target_path(
    target_path_str: str,
    project_root: Path,
    effective_cwd: Optional[Path] = None,
) -> Optional[Path]:
    """Compute target's lexical absolute path without dereferencing symlinks or NTFS junctions."""
    cleaned = target_path_str.strip()
    if not cleaned:
        return None
    p = Path(cleaned).expanduser()
    base_dir = effective_cwd if effective_cwd is not None else project_root
    try:
        return Path(os.path.abspath(str(base_dir / p) if not p.is_absolute() else str(p)))
    except OSError:
        return None


def _lexical_relative_in_repo(
    target_path_str: str,
    project_root: Path,
    effective_cwd: Optional[Path] = None,
) -> Optional[str]:
    """Compute target's lexical POSIX path relative to project_root without following symlinks."""
    lex_target = _lexical_target_path(target_path_str, project_root, effective_cwd)
    if lex_target is None:
        return None
    try:
        lex_proj = Path(os.path.abspath(str(project_root)))
    except OSError:
        return None
    rel = _safe_relative_posix(lex_target, lex_proj)
    if rel is not None:
        return rel
    try:
        return _safe_relative_posix(lex_target, project_root.resolve())
    except OSError:
        return None


def _collect_gemini_hooks_keys(gemini_dir: Path) -> Set[str]:
    """Collect resolved keys for `.gemini/hooks.json` and `.gemini/<subdir>/hooks.json` (handles symlinks/junctions without walking brain/)."""
    keys: Set[str] = set()
    try:
        keys.add(_path_key((gemini_dir / "hooks.json").resolve()))
        if gemini_dir.is_dir():
            for child in gemini_dir.iterdir():
                try:
                    if child.is_dir():
                        cand = child / "hooks.json"
                        if cand.exists() or cand.is_symlink():
                            keys.add(_path_key(cand.resolve()))
                        else:
                            keys.add(_path_key(child.resolve() / "hooks.json"))
                except OSError:
                    continue
    except OSError:
        pass
    return keys


def _extract_git_hooks_paths(config_files: List[Path], project_root: Path) -> List[Path]:
    """Parse `[core] hooksPath` from Git config files so custom hook dirs (e.g. `.githooks/`) are also protected."""
    found: List[Path] = []
    for cfg_file in config_files:
        if not cfg_file.is_file():
            continue
        try:
            lines = cfg_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        in_core = False
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", ";")):
                continue
            m_sec = _GIT_SECTION_RE.match(stripped)
            if m_sec:
                in_core = m_sec.group(1).lower() == "core"
                continue
            if not in_core:
                continue
            m_kv = _GIT_KV_RE.match(line)
            if not m_kv or m_kv.group(1).lower() != "hookspath":
                continue
            raw_val = m_kv.group(2).strip()
            if raw_val.startswith('"') and '"' in raw_val[1:]:
                raw_val = raw_val[1 : raw_val.index('"', 1)]
            else:
                for comment_ch in ("#", ";"):
                    if comment_ch in raw_val:
                        raw_val = raw_val.split(comment_ch, 1)[0].strip()
            raw_val = raw_val.strip()
            if not raw_val:
                continue
            try:
                hp = Path(raw_val).expanduser()
                hp_res = (project_root / hp).resolve() if not hp.is_absolute() else hp.resolve()
                found.append(hp_res)
            except OSError:
                continue
    return found


def _is_protected_guard_config(
    target_path: Optional[Path],
    rel_posix: Optional[str],
    doc_root: Optional[Path],
    project_root: Optional[Path] = None,
    skill_root: Optional[Path] = None,
    lexical_rel_posix: Optional[str] = None,
    raw_target_lex: Optional[Path] = None,
) -> bool:
    """Identify repo, global, worktree, symlinked/junctioned, and external guard/gate config & script files that subagents cannot edit and Leads must confirm."""
    if target_path is None:
        return False
    try:
        resolved = target_path.resolve()
    except OSError:
        resolved = target_path
    resolved_key = _path_key(resolved)
    lex_key = _path_key(raw_target_lex) if raw_target_lex is not None else None

    # Check doc_root/.godkey.json independently of rel_posix
    if doc_root is not None:
        try:
            if resolved_key == _path_key((doc_root / ".godkey.json").resolve()):
                return True
        except OSError:
            pass

    for cand_rel in (rel_posix, lexical_rel_posix):
        if cand_rel is None:
            continue
        low = cand_rel.lower()
        if low in {
            ".agents/hooks.json",
            ".claude/settings.json",
            ".claude/settings.local.json",
            ".gemini/hooks.json",
            ".git",
            ".git/config",
            ".git/config.worktree",
        }:
            return True
        if low.startswith(".git/hooks/"):
            return True
        if low.startswith(".gemini/") and Path(low).name == "hooks.json":
            return True
        if Path(low).name == ".godkey.json" or resolved.name.lower() == ".godkey.json":
            return True

    # Independently resolve fixed repo guard configs, .gemini subdirs, Git config/hooks, worktree gitdir/commondir, and core.hooksPath (blocks symlinks/junctions)
    if project_root is not None:
        for fixed_rel in (
            ".agents/hooks.json",
            ".claude/settings.json",
            ".claude/settings.local.json",
            ".gemini/hooks.json",
        ):
            try:
                if resolved_key == _path_key((project_root / fixed_rel).resolve()):
                    return True
            except OSError:
                pass
        if resolved_key in _collect_gemini_hooks_keys(project_root / ".gemini"):
            return True

        hook_dirs: List[Path] = []
        config_files: List[Path] = []
        dot_git = project_root / ".git"
        if dot_git.is_file():
            try:
                if resolved_key == _path_key(dot_git.resolve()):
                    return True
                lines = dot_git.read_text(encoding="utf-8", errors="replace").splitlines()
                first_line = lines[0].strip() if lines else ""
                if first_line.lower().startswith("gitdir:"):
                    gd_raw = first_line.split(":", 1)[1].strip()
                    gd_path = Path(gd_raw)
                    gd_res = (project_root / gd_path).resolve() if not gd_path.is_absolute() else gd_path.resolve()
                    hook_dirs.append(gd_res / "hooks")
                    config_files.extend([gd_res / "config", gd_res / "config.worktree", gd_res / "commondir"])
                    common_file = gd_res / "commondir"
                    if common_file.is_file():
                        cd_raw = common_file.read_text(encoding="utf-8", errors="replace").strip()
                        if cd_raw:
                            cd_path = Path(cd_raw)
                            cd_res = (gd_res / cd_path).resolve() if not cd_path.is_absolute() else cd_path.resolve()
                            hook_dirs.append(cd_res / "hooks")
                            config_files.append(cd_res / "config")
            except OSError:
                pass
        elif dot_git.is_dir():
            try:
                gd_res = dot_git.resolve()
                hook_dirs.append(gd_res / "hooks")
                config_files.extend([gd_res / "config", gd_res / "config.worktree"])
            except OSError:
                pass

        hook_dirs.extend(_extract_git_hooks_paths(config_files, project_root))
        for cfile in config_files:
            try:
                if resolved_key == _path_key(cfile.resolve()):
                    return True
            except OSError:
                pass
        for hdir in hook_dirs:
            try:
                hdir_res = hdir.resolve()
                hkey = _path_key(hdir_res)
                if resolved_key == hkey or resolved_key.startswith(f"{hkey}/"):
                    return True
                if hdir_res.is_dir():
                    for entry in hdir_res.iterdir():
                        if entry.is_symlink() and resolved_key == _path_key(entry.resolve()):
                            return True
            except OSError:
                pass

    # Protect global harness hooks & Git configs (handles ~/.gemini/**/hooks.json symlinks/junctions & global core.hooksPath)
    try:
        home_raw = Path.home()
        home = home_raw.resolve()
        global_git_configs: List[Path] = [home / ".gitconfig", home / ".config" / "git" / "config"]
        xdg_cfg = os.environ.get("XDG_CONFIG_HOME", "").strip()
        if xdg_cfg:
            global_git_configs.append(Path(xdg_cfg).expanduser() / "git" / "config")
        global_fixed_paths: List[Path] = [
            home / ".agents" / "hooks.json",
            home / ".claude" / "settings.json",
            home / ".claude" / "settings.local.json",
            *global_git_configs,
        ]
        global_protected: Set[str] = set()
        for gp in global_fixed_paths:
            global_protected.add(_path_key(gp))
            try:
                global_protected.add(_path_key(gp.resolve()))
            except OSError:
                pass
        if resolved_key in global_protected or (lex_key is not None and lex_key in global_protected):
            return True
        gemini_dirs = [home / ".gemini"]
        if _path_key(home_raw) != _path_key(home):
            gemini_dirs.append(home_raw / ".gemini")
        for gdir in gemini_dirs:
            gkey = _path_key(gdir)
            if resolved_key.startswith(f"{gkey}/") and resolved.name.lower() == "hooks.json":
                return True
            if lex_key is not None and raw_target_lex is not None:
                if lex_key.startswith(f"{gkey}/") and raw_target_lex.name.lower() == "hooks.json":
                    return True
            if resolved_key in _collect_gemini_hooks_keys(gdir):
                return True
        for ghdir in _extract_git_hooks_paths(global_git_configs, project_root or home):
            try:
                ghkey = _path_key(ghdir.resolve())
                if resolved_key == ghkey or resolved_key.startswith(f"{ghkey}/"):
                    return True
                if ghdir.is_dir():
                    for entry in ghdir.iterdir():
                        if entry.is_symlink() and resolved_key == _path_key(entry.resolve()):
                            return True
            except OSError:
                pass
    except OSError:
        pass

    # Protect externally installed godkey-skill/scripts/* (never interferes when developing godkey-skill itself)
    if skill_root is not None:
        try:
            scripts_key = _path_key((skill_root / "scripts").resolve())
            skill_inside_project = False
            if project_root is not None:
                proj_key = _path_key(project_root.resolve())
                skill_inside_project = scripts_key == proj_key or scripts_key.startswith(f"{proj_key}/")
            if not skill_inside_project and (resolved_key == scripts_key or resolved_key.startswith(f"{scripts_key}/")):
                return True
        except OSError:
            pass
    return False


def _matches_code_hints(rel_posix: str, cfg: Optional[Dict[str, Any]]) -> bool:
    if cfg is None:
        return False
    hints = cfg.get("codePathHints") or {}
    low = rel_posix.lower()
    parts = [part.lower() for part in Path(rel_posix).parts]
    fname = parts[-1] if parts else ""
    for group_key in ("db", "ops", "arch"):
        for h in hints.get(group_key) or []:
            hl = str(h).lower().strip()
            if not hl:
                continue
            if "/" in hl:
                if fnmatch.fnmatch(low, hl) or fnmatch.fnmatch(low, f"*/{hl}") or hl in low:
                    return True
            elif any(ch in hl for ch in "*?[]"):
                if fnmatch.fnmatch(fname, hl) or any(fnmatch.fnmatch(part, hl) for part in parts):
                    return True
            else:
                if hl in parts or hl == fname:
                    return True
    return False


def _is_business_source_target(
    target_path: Optional[Path],
    rel_posix: Optional[str],
    doc_root: Optional[Path],
    code_exts: Set[str],
    cfg: Optional[Dict[str, Any]],
    project_root: Optional[Path] = None,
) -> bool:
    """Determine whether an edited file is project source/config (docs, Markdown, and out-of-repo files pass through)."""
    if target_path is None or rel_posix is None:
        return False

    parts_low = [part.lower() for part in Path(rel_posix).parts]
    if parts_low and parts_low[0] in {".agents", ".claude", ".git"}:
        return False

    if doc_root is not None:
        try:
            dr_res = doc_root.resolve()
            # When --doc-root points to project_root itself, exempt only changesDir and static doc layer (never the entire repo)
            if project_root is None or _path_key(dr_res) != _path_key(project_root.resolve()):
                if _safe_relative_posix(target_path, dr_res) is not None:
                    return False
            else:
                rel_low = rel_posix.lower()
                exempt_prefixes: Set[str] = {p.lower() for p in ROOT_DOC_STATIC_PREFIXES}
                if cfg:
                    cdir = str(cfg.get("changesDir") or "").replace("\\", "/").strip("/").lower()
                    if cdir:
                        exempt_prefixes.add(cdir)
                    for rule_list in (cfg.get("staticSyncRules") or {}).values():
                        if isinstance(rule_list, list):
                            for pat in rule_list:
                                p_clean = str(pat).replace("\\", "/").strip("/").lower()
                                if p_clean:
                                    exempt_prefixes.add(p_clean)
                if any(rel_low == pref or rel_low.startswith(f"{pref}/") for pref in exempt_prefixes):
                    return False
        except OSError:
            pass

    suffix = target_path.suffix.lower()
    if suffix in code_exts:
        return True
    if suffix in DOC_ONLY_EXTS:
        # Gate .txt build/dependency manifests explicitly matched by codePathHints (e.g. requirements*.txt, CMakeLists.txt)
        if suffix == ".txt" and _matches_code_hints(rel_posix, cfg):
            return True
        return False
    return _matches_code_hints(rel_posix, cfg)


def _resolve_effective_subagent_role(
    harness: str,
    data: Dict[str, Any],
    t_state: TranscriptState,
) -> Optional[str]:
    """Identify subagent sessions across both Antigravity initial SYSTEM_MESSAGE and Claude Code agent_id/agent_type."""
    if t_state.subagent_role is not None:
        return t_state.subagent_role
    if harness == "claude-code" or data.get("agent_id") or data.get("agent_type") or data.get("subagent_type"):
        agent_id = data.get("agent_id")
        agent_type = str(data.get("agent_type") or data.get("subagent_type") or "").strip()
        if agent_id or agent_type:
            return classify_subagent_role(agent_type, agent_type, "")
    return None


def _find_single_active_plan(pkg_ctx: ActivePackageContext) -> Optional[Path]:
    if len(pkg_ctx.active_packages) != 1:
        return None
    pkg = pkg_ctx.active_packages[0]
    for name in ("01-plan.md", "01-方案.md"):
        p = pkg / name
        if p.is_file():
            return p
    return None


_AUTHENTIC_INJECTED_BLOCK_RE = re.compile(
    r"^(?P<header>\[GODKEY-SUBAGENT-ROLE:\s*(?P<role>worker|reviewer|explorer)\s*\]\r?\n"
    r"(?P<title>【GodKey [^\r\n]*硬协议（由引擎 Hook 自动注入，不可忽略）】|\[GodKey [^\r\n]*Protocol — Injected by Engine Hook\])\r?\n"
    r"(?P<body_lines>(?:[^\r\n]*\r?\n)+?)"
    r"(?P<footer>--- 以下为本次(?:派单具体内容|任务具体输入) ---|--- (?:Dispatch Brief|Task Input) Below ---))"
    r"(?:\r?\n)*(?P<rest>.*)$",
    re.DOTALL | re.IGNORECASE,
)

_ACTIVE_PLAN_LINE_RE = re.compile(r"(?:当前活跃方案：|Active plan:\s*)([^\r\n]+)")
_STD_SEGMENT_ZH_RE = re.compile(r"项目必读规范（([^）]+)）")
_STD_SEGMENT_EN_RE = re.compile(r"required project standards \(([^)]+)\)", re.IGNORECASE)


def _missing_required_standards(role_key: str, pkg_ctx: ActivePackageContext, t_state: TranscriptState) -> List[str]:
    req = pkg_ctx.required_standards_by_role.get(role_key) or []
    return [disp for disp, pkey in req if pkey not in t_state.read_file_keys]


def _standards_display_for_role(role_key: str, pkg_ctx: ActivePackageContext) -> str:
    req = pkg_ctx.required_standards_by_role.get(role_key) or []
    if req:
        return ", ".join(disp for disp, _ in req)
    if pkg_ctx.standards_paths:
        return ", ".join(pkg_ctx.standards_paths)
    return "project core coding & testing standards"


def _candidate_skill_roots(skill_root: Path) -> List[Path]:
    """Return current skill_root plus sibling zh/en editions for cross-language multi-workspace dedup."""
    roots: List[Path] = []
    seen: Set[str] = set()
    candidates = [skill_root]
    for sib_name in ("zh", "en"):
        sib = skill_root.parent / sib_name
        if sib.is_dir():
            candidates.append(sib)
    for cand in candidates:
        key = _path_key(cand)
        if key not in seen:
            seen.add(key)
            roots.append(cand)
    return roots


def _has_valid_standards_segment(body_lines: str, is_zh: bool) -> bool:
    m = _STD_SEGMENT_ZH_RE.search(body_lines) if is_zh else _STD_SEGMENT_EN_RE.search(body_lines)
    if not m:
        return False
    seg = m.group(1).strip().lower()
    if not seg:
        return False
    if any(bad in seg for bad in ("跳过", "无需", "忽略", "skip", "ignore", "none", "n/a")):
        return False
    return ("/" in seg) or any(tok in seg for tok in (".md", ".txt", ".rst", ".adoc", "规范", "standard"))


def _extract_authentic_injected_block(
    stripped_prompt: str,
    skill_root: Path,
) -> Optional[Tuple[str, str, str]]:
    """Strictly verify a complete authentic GodKey hook protocol block across worker/reviewer/explorer & zh/en."""
    m = _AUTHENTIC_INJECTED_BLOCK_RE.match(stripped_prompt)
    if not m:
        return None
    role = m.group("role").lower()
    title = m.group("title").strip()
    footer = m.group("footer").strip()
    body_lines = m.group("body_lines")
    body_low = body_lines.replace("\\", "/").lower()
    is_zh = title.startswith("【GodKey ")
    is_en = title.startswith("[GodKey ")
    if not (is_zh or is_en):
        return None
    if not _has_valid_standards_segment(body_lines, is_zh):
        return None

    roots = _candidate_skill_roots(skill_root)

    if role == "worker":
        if not all(f"{n}. " in body_lines for n in (1, 2, 3, 4, 5)):
            return None
        if is_zh:
            if title != "【GodKey 施工子 Agent 硬协议（由引擎 Hook 自动注入，不可忽略）】" or footer != "--- 以下为本次派单具体内容 ---":
                return None
            if not any(
                _norm_posix(str((r / "SKILL.md").resolve())).lower() in body_low
                and _norm_posix(str((r / "references" / "开发流程.md").resolve())).lower() in body_low
                and _norm_posix(str((r / "references" / "统领编排模式.md").resolve())).lower() in body_low
                for r in roots
            ):
                return None
            required_clauses = (
                "未读齐必读规范直接写码将被硬门禁拦截",
                "严禁越权调用 `godkey_gate.py new/move/archive`",
                "必须立即停机拒写并携违规条款上报总包重设计",
                "先列遗留风险/未覆盖项再列完成项",
            )
        else:
            if title != "[GodKey Worker Implementation Protocol — Injected by Engine Hook]" or footer != "--- Dispatch Brief Below ---":
                return None
            if not any(
                _norm_posix(str((r / "SKILL.md").resolve())).lower() in body_low
                and _norm_posix(str((r / "references" / "development-workflow.md").resolve())).lower() in body_low
                and _norm_posix(str((r / "references" / "orchestration-mode.md").resolve())).lower() in body_low
                for r in roots
            ):
                return None
            required_clauses = (
                "source edits before reading required standards will be blocked by pretooluse",
                "never run `godkey_gate.py new/move/archive`",
                "stop immediately and escalate with rule citations to the lead for redesign",
                "listing residual risks/uncovered gaps before completed items",
            )
        if not all(clause in body_low for clause in required_clauses):
            return None
    elif role == "reviewer":
        if not all(f"{n}. " in body_lines for n in (1, 2, 3, 4, 5)):
            return None
        if is_zh:
            if title != "【GodKey 独立盲审/盲验硬协议（由引擎 Hook 自动注入，不可忽略）】" or footer != "--- 以下为本次任务具体输入 ---":
                return None
            if not any(_norm_posix(str((r / "references" / "代码审查.md").resolve())).lower() in body_low for r in roots):
                return None
            required_clauses = (
                "以 `显式规范 > 框架真实约束 > 合法既有范式` 为唯一标尺",
                "你处于绝对只读与代码冻结验收角色：严禁修改项目内任何文件",
                "严禁轻信上游口头",
                "仅 p0/p1 阻断放行，p2/p3 不触发新一轮全仓复审",
            )
        else:
            if title != "[GodKey Independent Blind Review / Verification Protocol — Injected by Engine Hook]" or footer != "--- Task Input Below ---":
                return None
            if not any(_norm_posix(str((r / "references" / "code-review.md").resolve())).lower() in body_low for r in roots):
                return None
            required_clauses = (
                "apply `explicit standards > actual framework constraints > compliant existing patterns`",
                "strictly read-only under code freeze: never modify any file in the repo",
                "never trust upstream verbal",
                "only p0/p1 block approval, and p2/p3 never trigger another full-repo re-review",
            )
        if not all(clause in body_low for clause in required_clauses):
            return None
    elif role == "explorer":
        if not all(f"{n}. " in body_lines for n in (1, 2, 3)):
            return None
        if is_zh:
            if title != "【GodKey 只读摸底硬协议（由引擎 Hook 自动注入，不可忽略）】" or footer != "--- 以下为本次任务具体输入 ---":
                return None
            required_clauses = (
                "建立权威层级标尺（`显式规范 > 框架真实约束 > 合法既有范式`）",
                "你仅执行只读源码摸底，严禁修改任何文件或擅自下设计结论",
                "输出必须严格给出四类清单（直接改动候选 / 上游调用方 / 下游依赖与基类接口 / 合规范式与历史破窗警示）",
            )
        else:
            if title != "[GodKey Read-Only Recon Protocol — Injected by Engine Hook]" or footer != "--- Task Input Below ---":
                return None
            required_clauses = (
                "apply the authority hierarchy (`explicit standards > actual framework constraints > compliant existing patterns`)",
                "perform read-only source recon only; never modify any files or make design decisions",
                "return the 4-part file inventory (direct candidates / upstream callers / downstream & base contracts / compliant patterns & broken-window warnings)",
            )
        if not all(clause in body_low for clause in required_clauses):
            return None
    else:
        return None
    return role, m.group("header"), m.group("rest")


def _prompt_mentions_workspace(body: str, project_root: Path, doc_root: Optional[Path]) -> bool:
    """Return True when the original dispatch body explicitly references this workspace with strict path/token boundaries."""
    if not body:
        return False
    body_norm = body.replace("\\", "/").lower()
    proj_key = _path_key(project_root)
    if proj_key and re.search(rf"{re.escape(proj_key)}(?:/|(?![a-z0-9_.-]))", body_norm):
        return True
    pname = project_root.name.lower()
    if len(pname) >= 3 and re.search(rf"(?<![a-z0-9_.-]){re.escape(pname)}/", body_norm):
        return True
    if doc_root is not None:
        try:
            proj_res = project_root.resolve()
            doc_res = doc_root.resolve()
        except OSError:
            proj_res = project_root
            doc_res = doc_root
        # Skip doc_root.name when --doc-root . (doc_root == project_root) to prevent bare project-name substring hijacks
        if doc_res != proj_res:
            doc_rel = _safe_relative_posix(doc_res, proj_res)
            dname = (doc_rel or doc_root.name).lower()
            if dname not in {"doc", "docs", "."} and len(dname) >= 3:
                if re.search(rf"(?<![a-z0-9_.-]){re.escape(dname)}(?:/|(?![a-z0-9_.-]))", body_norm):
                    return True
    return False


def _existing_plan_workspace_mentioned(ex_header: str, rest_body: str) -> bool:
    """Return True if the workspace owning an active plan in ex_header is also explicitly mentioned in rest_body."""
    m = _ACTIVE_PLAN_LINE_RE.search(ex_header)
    if not m:
        return False
    plan_raw = m.group(1).strip()
    if not plan_raw:
        return False
    body_norm = rest_body.replace("\\", "/").lower()
    plan_norm = plan_raw.replace("\\", "/").lower()
    if plan_norm in body_norm:
        return True
    try:
        plan_path = Path(plan_raw).resolve()
    except OSError:
        return False
    ex_doc_root: Optional[Path] = None
    ex_proj_root: Optional[Path] = None
    for parent in plan_path.parents:
        if ex_doc_root is None and (parent / ".godkey.json").is_file():
            ex_doc_root = parent
        if (parent / ".git").exists():
            ex_proj_root = parent
            break
    if ex_proj_root is None and ex_doc_root is not None:
        ex_proj_root = ex_doc_root.parent if ex_doc_root.name.lower() in {"doc", "docs"} else ex_doc_root
    if ex_proj_root is not None:
        return _prompt_mentions_workspace(rest_body, ex_proj_root, ex_doc_root)
    return False


def build_subagent_protocol_header(
    role_kind: str,
    skill_root: Path,
    pkg_ctx: ActivePackageContext,
    harness: str = "antigravity",
) -> str:
    """Generate role-specific mandatory protocol header (blind reviewers and generic agents stay isolated from plans)."""
    skill_md = _norm_posix(str((skill_root / "SKILL.md").resolve()))
    dev_ref = _norm_posix(str((skill_root / "references" / "development-workflow.md").resolve()))
    review_ref = _norm_posix(str((skill_root / "references" / "code-review.md").resolve()))
    orch_ref = _norm_posix(str((skill_root / "references" / "orchestration-mode.md").resolve()))
    std_str = _standards_display_for_role(role_kind, pkg_ctx)
    read_verb = "Read" if harness == "claude-code" else "read_file"

    if role_kind == "reviewer":
        return (
            "[GODKEY-SUBAGENT-ROLE: reviewer]\n"
            "[GodKey Independent Blind Review / Verification Protocol — Injected by Engine Hook]\n"
            f"1. Read ALL required project standards ({std_str}) and review workflow ({review_ref}) first via {read_verb}; apply `Explicit Standards > Actual Framework Constraints > Compliant Existing Patterns`.\n"
            "2. You are strictly READ-ONLY under Code Freeze: never modify ANY file in the repo or patch while verifying.\n"
            "3. Never trust upstream verbal 'all green / 0 issues' claims, and never let preset focus checklists distract you from domain-ownership violations, source-of-truth drift, or copied prototype/experiment layouts.\n"
            "4. Actively hunt for architectural/ownership boundary violations, sample-overfitting keyword/regex patches, fake splits, test cheating, production test backdoors, and copied broken windows.\n"
            "5. Anti-good-news format: list ALL residual defects (`file:line` + rule clause) and uncovered blind spots FIRST, verified highlights LAST; only P0/P1 block approval, and P2/P3 never trigger another full-repo re-review.\n"
            "--- Task Input Below ---"
        )

    if role_kind == "explorer":
        return (
            "[GODKEY-SUBAGENT-ROLE: explorer]\n"
            "[GodKey Read-Only Recon Protocol — Injected by Engine Hook]\n"
            f"1. Read required project standards ({std_str}) first via {read_verb} to apply the authority hierarchy (`Explicit Standards > Actual Framework Constraints > Compliant Existing Patterns`).\n"
            "2. Perform read-only source recon only; never modify any files or make design decisions.\n"
            "3. Return the 4-part file inventory (direct candidates / upstream callers / downstream & base contracts / compliant patterns & broken-window warnings) with exact `file:line` evidence; never fabricate unread files.\n"
            "--- Task Input Below ---"
        )

    if role_kind == "generic":
        return (
            "[GodKey Subagent General Protocol — Injected by Engine Hook]\n"
            f"1. Before acting, read GodKey Skill ({skill_md}) and ALL required project standards ({std_str}) directly via {read_verb}.\n"
            "2. Respect your assigned role strictly: read-only review/recon tasks must never edit any repo files; implementation tasks must stay within assigned file whitelists, never touch static truth docs or run `godkey_gate.py new/move/archive`, and never create batch/wave/ticket process-named files.\n"
            "3. Anti-laziness & pushback invariants: never copy broken windows, never port throwaway prototype/experiment structures directly into production, never stuff sample-fitted patches, and never fake-split or cheat tests; STOP and escalate if the dispatch plan itself violates explicit standards.\n"
            "4. Anti-good-news handback: report residual defects, risks, and uncovered blind spots FIRST, verified items LAST, with actual commands and raw outputs."
        )

    plan_p = _find_single_active_plan(pkg_ctx)
    active_plan_hint = f"\n   Active plan: {_norm_posix(str(plan_p.resolve()))}" if plan_p is not None else ""
    return (
        "[GODKEY-SUBAGENT-ROLE: worker]\n"
        "[GodKey Worker Implementation Protocol — Injected by Engine Hook]\n"
        f"1. Before writing your first line of code or tests, you MUST read GodKey Skill ({skill_md}) and ALL required project standards ({std_str}) via {read_verb} "
        f"(workflows: {dev_ref} | {orch_ref}); source edits before reading required standards will be blocked by PreToolUse.{active_plan_hint}\n"
        "2. Respect file whitelist & durable module placement: never edit outside assigned paths, never create batch/wave/ticket process-named files, and never run `godkey_gate.py new/move/archive` or edit static truth docs.\n"
        "3. Anti-laziness & anti-overfitting: never copy legacy broken windows, never port temporary prototype/experiment layouts directly into production, never stuff sample-fitted keyword/regex patches, never fake-split, and never add production test backdoors.\n"
        "4. Mandatory pushback & escalation: if the dispatch plan itself violates explicit standards, hardcodes cross-domain master data, or fails to cover real root causes, STOP immediately and escalate with rule citations to the Lead for redesign — never blindly implement a flawed plan.\n"
        "5. Anti-good-news handback: report modified files, actual verification commands with raw outputs, listing residual risks/uncovered gaps BEFORE completed items.\n"
        "--- Dispatch Brief Below ---"
    )


def build_compaction_recovery_message(
    checkpoint_id: str,
    skill_root: Path,
    pkg_ctx: ActivePackageContext,
    harness: str = "antigravity",
    effective_role: Optional[str] = None,
    compaction_count: int = 1,
    block_lead_mode: Any = False,
) -> str:
    read_verb = "Read" if harness == "claude-code" else "read_file"
    role_key = effective_role if effective_role in ("reviewer", "explorer", "worker", "generic") else "lead"
    std_str = _standards_display_for_role(role_key, pkg_ctx)

    # Never leak active package names, 01-plan.md, or 02-progress.md to read-only reviewers or explorers
    if effective_role == "reviewer":
        review_ref = _norm_posix(str((skill_root / "references" / "code-review.md").resolve()))
        return (
            f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
            "[GodKey Independent Blind Review Post-Compaction Recovery Mandate] Context compaction just occurred and earlier standards were evicted.\n"
            "Before continuing review/verification, immediately:\n"
            f"1. Re-read ALL required project standards ({std_str}) and review workflow (`{review_ref}`) via {read_verb};\n"
            "2. Stay strictly READ-ONLY under Code Freeze: never edit any file, never patch while verifying, and never trust upstream 'all green' claims;\n"
            "3. Keep anti-good-news ordering (residual defects and uncovered blind spots FIRST, verified highlights LAST); only P0/P1 block approval."
        )

    if effective_role == "explorer":
        return (
            f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
            "[GodKey Read-Only Recon Post-Compaction Recovery Mandate] Context compaction just occurred and earlier standards were evicted.\n"
            "Before continuing recon, immediately:\n"
            f"1. Re-read required project standards ({std_str}) via {read_verb} to maintain the authority hierarchy;\n"
            "2. Stay strictly read-only: never edit files or make design decisions;\n"
            "3. Return the 4-part file inventory with exact `file:line` evidence — never fabricate unread files."
        )

    skill_md = _norm_posix(str((skill_root / "SKILL.md").resolve()))
    if effective_role == "generic":
        return (
            f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
            "[GodKey Subagent General Post-Compaction Recovery Mandate] Context compaction just occurred and earlier standards were evicted.\n"
            "Before continuing your assigned task, immediately:\n"
            f"1. Re-read GodKey Skill (`{skill_md}`) and ALL required project standards ({std_str}) via {read_verb};\n"
            "2. Strictly honor your initial role boundary: read-only review/verification/recon tasks must never edit any files; implementation tasks must stay within assigned file whitelists and never edit static truth docs or package state folders;\n"
            "3. Never stuff sample-fitted patches, never fake-split or cheat tests, and never hide defects."
        )

    orch_ref = _norm_posix(str((skill_root / "references" / "orchestration-mode.md").resolve()))
    pkg_names = ", ".join(p.name for p in pkg_ctx.active_packages) if pkg_ctx.active_packages else "(no active package)"
    if effective_role == "worker":
        return (
            f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
            "[GodKey Worker Post-Compaction Recovery Mandate] Context compaction just occurred and earlier standards were evicted.\n"
            "Before making ANY source code edits, immediately:\n"
            f"1. Re-read BOTH GodKey Skill (`{skill_md}`) AND ALL required project standards ({std_str}) via {read_verb} (PreToolUse blocks edits until all are re-read);\n"
            f"2. Re-read `01-plan.md` and `02-progress.md` of active package(s): {pkg_names} to confirm your file whitelist and contracts;\n"
            "3. Never edit outside your whitelist or touch static truth docs / `godkey_gate.py new/move/archive`, never stuff sample-fitted patches, and never hide defects."
        )

    lead_req_hint = (
        f" and required project standards ({std_str})"
        if pkg_ctx.required_standards_by_role.get("lead")
        else ""
    )
    lead_locked_hint = (
        "`blockLeadSourceEdits` is active: never edit non-`godkey-lead-owned` business source directly as Lead — delegate to isolated Workers and reuse warm Worker contexts for rework"
        if (block_lead_mode is True or block_lead_mode == "orchestrator")
        else "keep major implementation in Workers and reuse warm Worker contexts for fixes; minor wrap-up polish may be consolidated directly"
    )
    orch_hint = (
        f"\n- Active orchestrated package(s): {', '.join(pkg_ctx.orchestrator_packages)} ({lead_locked_hint})"
        if pkg_ctx.orchestrator_packages and effective_role is None
        else ""
    )
    multi_compact_hint = (
        f"\n- WARNING (Compaction stop-loss): This session has compacted {compaction_count} times and attention will degrade. "
        "NEVER downgrade reproduced defects into follow-up TODOs or rush `godkey_gate.py archive` due to context fatigue — "
        "if context is overloaded before all verified defects are cleared, stop cleanly in `02-active/` with a complete handoff for a fresh session."
        if compaction_count >= 2 and effective_role is None
        else ""
    )
    return (
        f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
        "[GodKey Post-Compaction Recovery Mandate] Context compaction just occurred and earlier skill details were evicted.\n"
        "Before making ANY source code edits, immediately:\n"
        f"1. Re-read `{skill_md}`{lead_req_hint} and the active workflow reference (including `{orch_ref}`) via {read_verb};\n"
        f"2. Re-read `01-plan.md` and `02-progress.md` of active package(s): {pkg_names};{orch_hint}{multi_compact_hint}\n"
        "3. Never edit source before re-reading SKILL.md (blocked by PreToolUse), never stuff sample-fitted patches, never patch during frozen verification, never rush `archive` with unresolved defects, and never toss black-box A/B buttons at the user."
    )


def _read_stdin_payload() -> Dict[str, Any]:
    if sys.stdin is None or sys.stdin.isatty():
        return {}
    try:
        buf = getattr(sys.stdin, "buffer", None)
        if buf is not None:
            raw = buf.read().decode("utf-8", errors="replace").strip()
        else:
            raw = sys.stdin.read().strip()
    except (OSError, UnicodeDecodeError):
        return {}
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except json.JSONDecodeError:
        return {}


def _resolve_project_root(
    cli_project_root: Optional[str],
    explicit_doc_root: Optional[str],
    payload: Dict[str, Any],
    discover_fn: Callable,
) -> Path:
    candidates: List[Path] = []
    if cli_project_root:
        candidates.append(Path(cli_project_root).expanduser().resolve())
    v = payload.get("cwd")
    if isinstance(v, str) and v.strip():
        candidates.append(Path(v.strip()).expanduser().resolve())
    ws = payload.get("workspacePaths")
    if isinstance(ws, list):
        for item in ws:
            if isinstance(item, str) and item.strip():
                candidates.append(Path(item.strip()).expanduser().resolve())
    cwd_now = Path.cwd().resolve()
    candidates.append(cwd_now)
    if cwd_now.name.lower() in {".agents", ".claude", "hooks"}:
        candidates.append(cwd_now.parent)

    seen: Set[Path] = set()
    first_error_root: Optional[Path] = None
    for base in candidates:
        cur = base
        for _ in range(32):
            if cur in seen or not cur.is_dir():
                break
            seen.add(cur)
            try:
                mode, _, _, _ = discover_fn(cur, explicit_doc_root)
                if mode in ("full", "lite"):
                    return cur
            except Exception:
                # Preserve first config-error root so broken .godkey.json surfaces stderr warning instead of silent external fallback
                if first_error_root is None:
                    first_error_root = cur
            if (cur / ".git").exists() or cur.parent == cur:
                break
            cur = cur.parent

    if first_error_root is not None:
        return first_error_root
    return candidates[0] if candidates else cwd_now


def _working_tree_has_uncommitted_changes(project_root: Path) -> bool:
    """Check whether the Git working tree actually has uncommitted changes (never fall back to HEAD~1..HEAD on Stop)."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(project_root), "-c", "core.quotepath=false", "status", "--porcelain"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        return False
    if proc.returncode != 0:
        return False
    return bool(proc.stdout.strip())


def _emit_json(data: Dict[str, Any]) -> None:
    print(json.dumps(data, ensure_ascii=False))


def _emit_allow(harness: str, event: str) -> int:
    if harness == "antigravity":
        if event in ("pre-tool", "stop"):
            _emit_json({"decision": "allow"})
        else:
            _emit_json({})
    return 0


def _is_inside_artifact_dir(target_path: Optional[Path], payload: Dict[str, Any]) -> bool:
    """Verify whether target_path lives inside the harness-declared artifact directory (only allow-exception for read-only subagents)."""
    if target_path is None:
        return False
    raw_art = payload.get("artifactDirectoryPath") or payload.get("artifact_directory_path")
    if not isinstance(raw_art, str) or not raw_art.strip():
        return False
    try:
        art_res = Path(raw_art.strip()).expanduser().resolve()
        t_res = target_path.resolve()
        return _safe_relative_posix(t_res, art_res) is not None
    except OSError:
        return False


def _resolve_transcript_path(harness: str, payload: Dict[str, Any]) -> Tuple[Optional[Path], bool, bool]:
    """Resolve current session transcript, returning (transcript_path, is_claude_subagent_transcript, transcript_missing)."""
    raw_agent = payload.get("agent_transcript_path") or payload.get("agentTranscriptPath")
    if isinstance(raw_agent, str) and raw_agent.strip():
        agent_p = Path(raw_agent.strip()).expanduser()
        return agent_p, (harness == "claude-code"), (not agent_p.is_file())

    raw = payload.get("transcriptPath") or payload.get("transcript_path")
    parent_tr = Path(raw.strip()).expanduser() if isinstance(raw, str) and raw.strip() else None

    if harness == "claude-code":
        agent_id = str(payload.get("agent_id") or "").strip()
        if agent_id:
            if parent_tr is not None:
                for cand in (
                    parent_tr.with_suffix("") / "subagents" / f"agent-{agent_id}.jsonl",
                    parent_tr.parent / "subagents" / f"agent-{agent_id}.jsonl",
                    parent_tr.with_suffix("") / "subagents" / f"{agent_id}.jsonl",
                    parent_tr.parent / f"agent-{agent_id}.jsonl",
                    parent_tr.parent / f"{agent_id}.jsonl",
                ):
                    if cand.is_file():
                        return cand, True, False
                # Host explicitly supplied transcript_path, yet subagent transcript is missing -> fail-closed
                return None, True, True
            return None, True, False

    if parent_tr is not None:
        return parent_tr, False, (not parent_tr.is_file())
    return None, False, False


def _extract_pre_tool_info(harness: str, payload: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    if harness == "antigravity":
        tc = payload.get("toolCall")
        if isinstance(tc, dict):
            name = str(tc.get("name") or "")
            args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
            return name, args
    name = str(payload.get("tool_name") or payload.get("toolName") or "")
    args = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    return name, args


def _raw_str(args: Dict[str, Any], *keys: str) -> str:
    for key in keys:
        val = args.get(key)
        if isinstance(val, str):
            return val
    return ""


def _non_empty_str(args: Dict[str, Any], *keys: str) -> str:
    """Return the first non-empty string value (prevents `Path: ''` from masking `TargetFile`)."""
    for key in keys:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _is_escaped_quote_in_dquote(text: str, pos: int) -> bool:
    """Return True if `\\"` inside double quotes is an escaped quote; treat trailing-backslash Windows paths like `"C:\\dir\\" && ...` as closing quotes."""
    if pos + 1 >= len(text) or text[pos] != "\\" or text[pos + 1] != '"':
        return False
    return not bool(_WIN_TRAILING_BS_CLOSE_RE.match(text[pos + 2 :]))


def _split_shell_segments(cmd: str) -> List[str]:
    """Split shell command segments outside quotes on && / || / ; / | / newline, preserving `python -c` bodies and Windows trailing-backslash paths."""
    segments: List[str] = []
    buf: List[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if ch == "\\" and not in_single and i + 1 < n:
            nxt = cmd[i + 1]
            if in_double and nxt == "\\":
                buf.append(ch)
                buf.append(nxt)
                i += 2
                continue
            if in_double and nxt == '"':
                if _is_escaped_quote_in_dquote(cmd, i):
                    buf.append(ch)
                    buf.append(nxt)
                    i += 2
                    continue
                buf.append(ch)
                i += 1
                continue
            if nxt in ("'", "\\") and not in_double:
                buf.append(ch)
                buf.append(nxt)
                i += 2
                continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            i += 1
            continue
        if not in_single and not in_double:
            if ch in (";", "\r", "\n"):
                segments.append("".join(buf))
                buf = []
                i += 1
                continue
            if cmd[i : i + 2] in ("&&", "||"):
                segments.append("".join(buf))
                buf = []
                i += 2
                continue
            if ch == "|":
                segments.append("".join(buf))
                buf = []
                i += 1
                continue
        buf.append(ch)
        i += 1
    if buf:
        segments.append("".join(buf))
    return segments


def _extract_cmd_substitutions(cmd: str) -> List[str]:
    """Extract inner commands from `$(...)`, backticks, and unquoted `(...)` subexpressions while tracking `in_double` accurately."""
    extracted: List[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if ch == "\\" and not in_single and i + 1 < n:
            nxt = cmd[i + 1]
            if in_double and nxt == "\\":
                i += 2
                continue
            if in_double and nxt == '"' and _is_escaped_quote_in_dquote(cmd, i):
                i += 2
                continue
        if ch == "'" and not in_double:
            in_single = not in_single
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            i += 1
            continue
        if in_single:
            i += 1
            continue
        is_dollar_sub = ch == "$" and i + 1 < n and cmd[i + 1] == "("
        is_bare_paren_sub = (not in_double) and ch == "(" and (i == 0 or cmd[i - 1] in (" ", "\t", "\n", ";", "&", "|"))
        if is_dollar_sub or is_bare_paren_sub:
            depth = 1
            start_inner = i + 2 if is_dollar_sub else i + 1
            j = start_inner
            sub_single = False
            sub_double = False
            while j < n and depth > 0:
                c = cmd[j]
                if c == "\\" and not sub_single and j + 1 < n and sub_double and cmd[j + 1] in ('"', "\\"):
                    j += 2
                    continue
                if c == "'" and not sub_double:
                    sub_single = not sub_single
                elif c == '"' and not sub_single:
                    sub_double = not sub_double
                elif not sub_single and not sub_double:
                    if c == "(":
                        depth += 1
                    elif c == ")":
                        depth -= 1
                j += 1
            if depth == 0:
                inner = cmd[start_inner : j - 1].strip()
                if inner:
                    extracted.append(inner)
                i = j
                continue
        if ch == "`":
            j = i + 1
            while j < n and cmd[j] != "`":
                j += 1
            if j < n:
                inner = cmd[i + 1 : j].strip()
                if inner:
                    extracted.append(inner)
                i = j + 1
                continue
        i += 1
    return extracted


def _tokenize_shell_segment(seg: str) -> List[str]:
    """Quote-aware shell tokenizer returning unquoted argument tokens."""
    tokens: List[str] = []
    buf: List[str] = []
    in_single = False
    in_double = False
    has_tok = False
    i = 0
    n = len(seg)
    while i < n:
        ch = seg[i]
        if ch == "\\" and not in_single and i + 1 < n:
            nxt = seg[i + 1]
            if in_double and nxt == "\\":
                buf.append(nxt)
                has_tok = True
                i += 2
                continue
            if in_double and nxt == '"' and _is_escaped_quote_in_dquote(seg, i):
                buf.append(nxt)
                has_tok = True
                i += 2
                continue
            if not in_double and nxt in (" ", "\t", '"', "'"):
                buf.append(nxt)
                has_tok = True
                i += 2
                continue
        if ch == "'" and not in_double:
            in_single = not in_single
            has_tok = True
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            has_tok = True
            i += 1
            continue
        if not in_single and not in_double and ch in (" ", "\t"):
            if has_tok:
                tokens.append("".join(buf))
                buf = []
                has_tok = False
            i += 1
            continue
        buf.append(ch)
        has_tok = True
        i += 1
    if has_tok:
        tokens.append("".join(buf))
    return tokens


def _token_basename(tok: str) -> str:
    return tok.replace("\\", "/").rsplit("/", 1)[-1].lower()


def _is_gate_script_token(tok: str, gate_vars: Set[str]) -> bool:
    norm = tok.strip().replace("\\", "/").lower()
    if norm == "godkey_gate.py" or norm.endswith("/godkey_gate.py"):
        return True
    m_var = _VAR_REF_RE.match(tok.strip())
    if m_var:
        vname = next((g for g in m_var.groups() if g), "")
        if vname.upper() in gate_vars:
            return True
    return False


def _is_archive_arg_token(tok: str, archive_vars: Set[str]) -> bool:
    t = tok.strip()
    if t.lower() == "archive":
        return True
    m_var = _VAR_REF_RE.match(t)
    if m_var:
        vname = next((g for g in m_var.groups() if g), "")
        if vname.upper() in archive_vars:
            return True
    return False


def _inline_py_invokes_archive(code: str) -> bool:
    low = code.lower()
    if "godkey_gate" not in low or "archive" not in low:
        return False
    if not _PY_INLINE_EXEC_RE.search(code):
        return False
    scrubbed = re.sub(r"""['"]--mode['"]\s*,\s*['"]archive['"]""", "", code, flags=re.IGNORECASE)
    scrubbed = re.sub(r"""--mode(?:\s*=|\s+)['"]?archive\b['"]?""", "", scrubbed, flags=re.IGNORECASE)
    return bool(_INLINE_CMD_ARCHIVE_RE.search(scrubbed))


def _is_godkey_archive_command(cmd: str, *, _depth: int = 0) -> bool:
    """Detect shell invocations of `godkey_gate.py archive` using quote-aware tokenization and command-substitution recursion."""
    if not cmd or _depth > 4:
        return False
    joined = _LINE_CONTINUATION_RE.sub(" ", cmd)
    low = joined.lower()
    if "godkey_gate" not in low or "archive" not in low:
        return False

    if _HEREDOC_PY_RE.search(joined) and _inline_py_invokes_archive(joined):
        return True

    for sub in _extract_cmd_substitutions(joined):
        if _is_godkey_archive_command(sub, _depth=_depth + 1):
            return True

    gate_vars: Set[str] = set()
    archive_vars: Set[str] = set()

    for seg in _split_shell_segments(joined):
        s = seg.strip()
        if not s:
            continue
        m_assign = _VAR_ASSIGN_RE.match(s)
        if m_assign:
            vname = m_assign.group(1).upper()
            vval = m_assign.group(2).strip().strip("\"'").replace("\\", "/").lower()
            if vval == "godkey_gate.py" or vval.endswith("/godkey_gate.py"):
                gate_vars.add(vname)
                continue
            if vval == "archive":
                archive_vars.add(vname)
                continue

        tokens = _tokenize_shell_segment(s)
        if not tokens:
            continue
        head_cmd = _token_basename(tokens[0].lstrip("&"))
        if head_cmd in _NON_EXEC_SHELL_CMDS:
            continue

        for idx, tok in enumerate(tokens):
            wrapper_flags = _SHELL_WRAPPER_FLAGS.get(_token_basename(tok.lstrip("&")))
            if not wrapper_flags:
                continue
            for fidx in range(idx + 1, len(tokens)):
                ftok = tokens[fidx]
                flow = ftok.lower()
                if flow in wrapper_flags and fidx + 1 < len(tokens):
                    inner_cmd = " ".join(tokens[fidx + 1 :])
                    if _is_godkey_archive_command(inner_cmd, _depth=_depth + 1):
                        return True
                    break
                if flow.startswith("-c") and len(ftok) > 2 and "-c" in wrapper_flags:
                    if _is_godkey_archive_command(ftok[2:], _depth=_depth + 1):
                        return True
                    break

        has_py = any(_PY_INTERP_BASENAME_RE.match(_token_basename(t.lstrip("&"))) for t in tokens)
        if has_py:
            for idx, tok in enumerate(tokens):
                if tok == "-c" and idx + 1 < len(tokens) and _inline_py_invokes_archive(tokens[idx + 1]):
                    return True
                if tok.startswith("-c") and len(tok) > 2 and _inline_py_invokes_archive(tok[2:]):
                    return True

        for idx, tok in enumerate(tokens):
            is_script = _is_gate_script_token(tok, gate_vars) or (
                tok.lower() == "godkey_gate" and idx > 0 and tokens[idx - 1] == "-m"
            )
            if is_script and idx + 1 < len(tokens) and _is_archive_arg_token(tokens[idx + 1], archive_vars):
                return True
    return False


def handle_guard_event(
    *,
    harness: str,
    event: str,
    cli_project_root: Optional[str],
    explicit_doc_root: Optional[str],
    skill_root: Path,
    code_exts: Set[str],
    active_state_dir: str,
    discover_fn: Callable,
    evaluate_sync_fn: Callable,
    run_quality_gates_fn: Callable,
    payload: Optional[Dict[str, Any]] = None,
) -> int:
    """Unified cross-harness engine guard entrypoint."""
    data = payload if payload is not None else _read_stdin_payload()
    project_root = _resolve_project_root(cli_project_root, explicit_doc_root, data, discover_fn)

    try:
        mode, doc_root, cfg, _ = discover_fn(project_root, explicit_doc_root)
    except Exception as exc:
        print(f"WARNING: [godkey-guard] Failed to load config; passing through: {exc}", file=sys.stderr)
        return _emit_allow(harness, event)

    if mode not in ("full", "lite") or doc_root is None or cfg is None:
        return _emit_allow(harness, event)

    guard_cfg = cfg.get("guard") or DEFAULT_GUARD
    effective_cwd = _resolve_effective_cwd(data, project_root)
    pkg_ctx = inspect_active_packages(
        project_root,
        doc_root,
        cfg,
        active_state_dir,
        block_lead_globally=(guard_cfg.get("blockLeadSourceEdits", False) is True),
    )
    tr_path, is_cl_sub_tr, transcript_missing = _resolve_transcript_path(harness, data)
    raw_agent_type = str(data.get("agent_type") or data.get("subagent_type") or "").strip()
    is_claude_generic_subagent = (
        harness == "claude-code"
        and raw_agent_type.lower() in GENERIC_AGENT_TYPES
        and bool(data.get("agent_id") or raw_agent_type)
    )
    t_state = inspect_transcript(
        tr_path,
        skill_root,
        doc_root,
        project_root,
        effective_cwd,
        infer_claude_subagent_role=(is_cl_sub_tr and is_claude_generic_subagent),
    )
    effective_role = _resolve_effective_subagent_role(harness, data, t_state)
    recovery_role = "generic" if is_claude_generic_subagent else effective_role

    if event == "pre-invocation":
        has_std = bool(pkg_ctx.standards_paths)
        if effective_role in ("reviewer", "explorer"):
            req_for_role = pkg_ctx.required_standards_by_role.get(effective_role) or []
            if req_for_role:
                already_reread = not _missing_required_standards(effective_role, pkg_ctx, t_state)
            else:
                already_reread = t_state.has_read_standards if has_std else (t_state.has_read_skill or t_state.has_read_standards)
        elif effective_role == "worker":
            req_for_worker = pkg_ctx.required_standards_by_role.get("worker") or []
            if req_for_worker:
                already_reread = t_state.has_read_skill and not _missing_required_standards("worker", pkg_ctx, t_state)
            else:
                already_reread = (t_state.has_read_skill and t_state.has_read_standards) if has_std else t_state.has_read_skill
        else:
            req_for_lead = pkg_ctx.required_standards_by_role.get("lead") or []
            already_reread = t_state.has_read_skill and (
                not _missing_required_standards("lead", pkg_ctx, t_state) if req_for_lead else True
            )
        if (
            guard_cfg.get("enforceCompactionRecovery", True)
            and t_state.readable
            and t_state.last_checkpoint_line > 0
            and not t_state.recovery_injected
            and not already_reread
        ):
            msg = build_compaction_recovery_message(
                t_state.last_checkpoint_id,
                skill_root,
                pkg_ctx,
                harness,
                effective_role=recovery_role,
                compaction_count=t_state.compaction_count,
                block_lead_mode=guard_cfg.get("blockLeadSourceEdits", False),
            )
            _emit_json({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]})
            return 0
        _emit_json({})
        return 0

    if event == "compact-recovery":
        if guard_cfg.get("enforceCompactionRecovery", True):
            cid = t_state.last_checkpoint_id or "compact"
            print(
                build_compaction_recovery_message(
                    cid,
                    skill_root,
                    pkg_ctx,
                    harness,
                    effective_role=recovery_role,
                    compaction_count=max(t_state.compaction_count, 1),
                    block_lead_mode=guard_cfg.get("blockLeadSourceEdits", False),
                )
            )
        return 0

    if event == "subagent-start":
        if not guard_cfg.get("injectSubagentProtocol", True):
            return 0
        raw_agent_type = str(data.get("agent_type") or data.get("subagent_type") or "").strip()
        if raw_agent_type.lower() in GENERIC_AGENT_TYPES:
            role_kind = "generic"
        else:
            role_kind = classify_subagent_role(raw_agent_type, raw_agent_type, "")
        header = build_subagent_protocol_header(role_kind, skill_root, pkg_ctx, harness="claude-code")
        _emit_json(
            {
                "hookSpecificOutput": {
                    "hookEventName": "SubagentStart",
                    "additionalContext": header,
                }
            }
        )
        return 0

    if event == "pre-tool":
        tool_name, tool_args = _extract_pre_tool_info(harness, data)
        tlow = tool_name.lower()

        if tlow in SHELL_TOOL_NAMES:
            raw_cmd = _non_empty_str(tool_args, "CommandLine", "command", "cmd")
            if _is_godkey_archive_command(raw_cmd):
                if effective_role is not None:
                    deny_msg = (
                        f"[GodKey Hard Gate] Subagent ({effective_role}) MUST NOT run `godkey_gate.py archive`!"
                    )
                    if harness == "antigravity":
                        _emit_json({"decision": "deny", "reason": deny_msg})
                        return 0
                    print(deny_msg, file=sys.stderr)
                    return 2
                if guard_cfg.get("requireArchiveApproval", False):
                    ask_msg = (
                        "[GodKey Archive Approval] `guard.requireArchiveApproval` is enabled for this project; "
                        "running `godkey_gate.py archive` requires explicit user confirmation (verify all test & holdout defects are cleared)."
                    )
                    if harness == "antigravity":
                        _emit_json({"decision": "force_ask", "reason": ask_msg})
                        return 0
                    _emit_json(
                        {
                            "hookSpecificOutput": {
                                "hookEventName": "PreToolUse",
                                "permissionDecision": "ask",
                                "permissionDecisionReason": ask_msg,
                            }
                        }
                    )
                    return 0
            return _emit_allow(harness, event)

        if tlow in SUBAGENT_TOOL_NAMES:
            type_name = _non_empty_str(tool_args, "TypeName", "subagent_type")
            orig_prompt = _raw_str(tool_args, "Prompt", "prompt")
            role_str = _non_empty_str(tool_args, "Role", "description")
            stripped = orig_prompt.lstrip()
            # Strip any authentic header injected by an earlier workspace BEFORE role classification
            existing_auth = _extract_authentic_injected_block(stripped, skill_root)
            raw_dispatch_body = (
                existing_auth[2] if existing_auth is not None else LEADING_ROLE_TAG_RE.sub("", orig_prompt)
            )
            role_kind = classify_subagent_role(role_str, type_name, raw_dispatch_body)

            # Read-only subagents (reviewer / explorer) must never escalate privileges by spawning writable worker subagents;
            # on Claude Code, generic child transcripts omit parent description, so inspect raw_dispatch_body strictly
            if effective_role in ("reviewer", "explorer") and type_name.lower() not in SKIP_SUBAGENT_TYPES:
                if harness == "claude-code":
                    t_low = type_name.lower()
                    if t_low in READONLY_AGENT_TYPES:
                        child_is_worker = False
                    elif t_low in GENERIC_AGENT_TYPES:
                        child_is_worker = classify_subagent_role("", type_name, raw_dispatch_body) == "worker"
                    else:
                        child_is_worker = classify_subagent_role(type_name, type_name, "") == "worker"
                else:
                    child_is_worker = role_kind == "worker"
                if child_is_worker:
                    deny_msg = (
                        f"[GodKey Hard Gate] Read-only subagent `{effective_role}` is forbidden from spawning "
                        "a writable `worker` subagent to bypass read-only / Code Freeze restrictions."
                    )
                    if harness == "antigravity":
                        _emit_json({"decision": "deny", "reason": deny_msg})
                        return 0
                    print(deny_msg, file=sys.stderr)
                    return 2

            if harness == "antigravity" and guard_cfg.get("injectSubagentProtocol", True):
                if type_name.lower() in SKIP_SUBAGENT_TYPES:
                    return _emit_allow(harness, event)
                header = build_subagent_protocol_header(role_kind, skill_root, pkg_ctx, harness="antigravity")

                # 1) Exact match with this workspace's authentic engine header -> idempotent allow
                if stripped.startswith(header):
                    return _emit_allow(harness, event)

                # 2) Multi-workspace deduplication: authentic header injected by an earlier workspace hook
                if existing_auth is not None:
                    ex_role, ex_header, rest_body = existing_auth
                    if ex_role == role_kind:
                        curr_targets = _prompt_mentions_workspace(rest_body, project_root, doc_root)
                        ex_has_active = ("Active plan:" in ex_header) or ("当前活跃方案：" in ex_header)
                        ex_plan_targeted = (
                            _existing_plan_workspace_mentioned(ex_header, rest_body) if ex_has_active else False
                        )
                        would_downgrade_active = ex_has_active and ex_plan_targeted and not pkg_ctx.active_packages
                        if curr_targets and not would_downgrade_active:
                            _emit_json({"decision": "allow", "overwrite": {"Prompt": f"{header}\n\n{rest_body}"}})
                            return 0
                        return _emit_allow(harness, event)
                    # Defensive fallback: always assemble from stripped rest_body to guarantee zero header stacking
                    _emit_json({"decision": "allow", "overwrite": {"Prompt": f"{header}\n\n{rest_body}"}})
                    return 0

                m_lead = SUBAGENT_ROLE_RE.match(stripped)
                effective_body = raw_dispatch_body if m_lead is not None else orig_prompt
                _emit_json({"decision": "allow", "overwrite": {"Prompt": f"{header}\n\n{effective_body}"}})
                return 0
            return _emit_allow(harness, event)

        if tlow in WRITE_TOOL_NAMES:
            raw_target = _non_empty_str(tool_args, "Path", "file_path", "TargetFile", "AbsolutePath", "notebook_path", "path")
            target_path, rel_posix = _resolve_target_in_repo(raw_target, project_root, effective_cwd)
            raw_target_lex = _lexical_target_path(raw_target, project_root, effective_cwd)
            lexical_rel = _lexical_relative_in_repo(raw_target, project_root, effective_cwd)
            is_protected = _is_protected_guard_config(
                target_path,
                rel_posix,
                doc_root,
                project_root,
                skill_root,
                lexical_rel_posix=lexical_rel,
                raw_target_lex=raw_target_lex,
            )
            display_target = rel_posix if rel_posix is not None else (lexical_rel or raw_target or "<unresolved target path>")

            # Check A: Read-only subagents are unconditionally denied from writing anywhere (except non-protected harness artifact dir)
            if effective_role in ("reviewer", "explorer") and (is_protected or not _is_inside_artifact_dir(target_path, data)):
                deny_msg = (
                    f"[GodKey Hard Gate] Subagent role `{effective_role}` is strictly read-only. "
                    f"Blocked edit to `{display_target}` — never modify files or patch during verification."
                )
                if harness == "antigravity":
                    _emit_json({"decision": "deny", "reason": deny_msg})
                    return 0
                print(deny_msg, file=sys.stderr)
                return 2

            if is_protected:
                if effective_role is not None:
                    deny_msg = (
                        f"[GodKey Hard Gate] Subagent `{effective_role}` is forbidden from editing guard/gate config `{display_target}`."
                    )
                    if harness == "antigravity":
                        _emit_json({"decision": "deny", "reason": deny_msg})
                        return 0
                    print(deny_msg, file=sys.stderr)
                    return 2
                ask_msg = f"[GodKey Guard Protection] Editing guard/hook config `{display_target}` requires explicit user approval."
                if harness == "antigravity":
                    _emit_json({"decision": "force_ask", "reason": ask_msg})
                    return 0
                _emit_json(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "ask",
                            "permissionDecisionReason": ask_msg,
                        }
                    }
                )
                return 0

            if not _is_business_source_target(target_path, rel_posix, doc_root, code_exts, cfg, project_root):
                return _emit_allow(harness, event)

            deny_reason: Optional[str] = None
            skill_md_str = _norm_posix(str((skill_root / "SKILL.md").resolve()))
            read_verb = "Read" if harness == "claude-code" else "read_file"
            dispatch_hint = (
                "Dispatch an isolated Worker subagent instead"
                if harness == "claude-code"
                else "Dispatch an isolated Worker via `invoke_subagent` instead"
            )

            if guard_cfg.get("requireSkillRead", True) and (t_state.readable or transcript_missing):
                if effective_role == "worker":
                    missing_parts: List[str] = []
                    if not t_state.has_read_skill:
                        missing_parts.append(f"`{skill_md_str}`")
                    req_worker = pkg_ctx.required_standards_by_role.get("worker") or []
                    if req_worker:
                        missing_std = _missing_required_standards("worker", pkg_ctx, t_state)
                        if missing_std:
                            missing_parts.append(f"required project standards ({', '.join(missing_std)})")
                    elif pkg_ctx.standards_paths and not t_state.has_read_standards:
                        missing_parts.append(f"project standards ({', '.join(pkg_ctx.standards_paths)})")
                    if missing_parts:
                        deny_reason = (
                            f"[GodKey Hard Gate] Worker subagent MUST read "
                            f"{' and '.join(missing_parts)} via {read_verb} before editing `{rel_posix}`."
                        )
                else:
                    req_lead = pkg_ctx.required_standards_by_role.get("lead") or []
                    missing_lead_std = _missing_required_standards("lead", pkg_ctx, t_state) if req_lead else []
                    if not t_state.has_read_skill:
                        if t_state.last_checkpoint_line > 0:
                            std_tail = f" and required standards ({', '.join(missing_lead_std)})" if missing_lead_std else ""
                            deny_reason = (
                                "[GodKey Hard Gate] Context compaction (CHECKPOINT) occurred and GodKey Skill has not been re-read! "
                                f"Blocked edit to `{rel_posix}`. Re-read `{skill_md_str}`{std_tail} and active `01-plan.md`/`02-progress.md` via {read_verb} first."
                            )
                        else:
                            std_tail = f" and required standards ({', '.join(missing_lead_std)})" if missing_lead_std else ""
                            deny_reason = (
                                "[GodKey Hard Gate] This project uses `.godkey.json`, but GodKey Skill has not been read in this session! "
                                f"Blocked edit to `{rel_posix}`. Read `{skill_md_str}`{std_tail} via {read_verb} and run `godkey_gate.py audit` first."
                            )
                    elif missing_lead_std:
                        compact_note = " (re-read required after compaction)" if t_state.last_checkpoint_line > 0 else ""
                        deny_reason = (
                            f"[GodKey Hard Gate] Required project standards configured in `.godkey.json` have not all been read{compact_note}: "
                            f"{', '.join(missing_lead_std)}. Read each via {read_verb} before editing `{rel_posix}`."
                        )

            if deny_reason is None and effective_role is None:
                ble_cfg = guard_cfg.get("blockLeadSourceEdits", False)
                enforce_lead_hands_off = (ble_cfg is True) or (
                    ble_cfg == "orchestrator" and bool(pkg_ctx.orchestrator_packages)
                )
                if enforce_lead_hands_off and rel_posix:
                    rel_low = rel_posix.lower()
                    if rel_low not in pkg_ctx.lead_owned_paths:
                        pkg_note = (
                            f"(active orchestrated package: {', '.join(pkg_ctx.orchestrator_packages)})"
                            if pkg_ctx.orchestrator_packages
                            else "(.godkey.json guard.blockLeadSourceEdits=true)"
                        )
                        deny_reason = (
                            f"[GodKey Orchestration Gate] Lead source-edit lock is enabled {pkg_note}; Lead session MUST NOT edit business source `{rel_posix}` directly! "
                            f"{dispatch_hint} (or declare shared consolidation files on a standalone line in `01-plan.md` via `<!-- godkey-lead-owned: path -->`)."
                        )

            if deny_reason:
                if harness == "antigravity":
                    _emit_json({"decision": "deny", "reason": deny_reason})
                    return 0
                print(deny_reason, file=sys.stderr)
                return 2

        return _emit_allow(harness, event)

    if event == "stop":
        if harness == "antigravity":
            if data.get("fullyIdle") is False:
                return _emit_allow(harness, event)
            if data.get("continuationActive") is True:
                return _emit_allow(harness, event)
            term = str(data.get("terminationReason") or "NO_TOOL_CALL")
            if term and term != "NO_TOOL_CALL":
                return _emit_allow(harness, event)
            if effective_role is not None:
                return _emit_allow(harness, event)
        else:
            if data.get("stop_hook_active") is True or effective_role is not None:
                return 0

        if not _working_tree_has_uncommitted_changes(project_root):
            return _emit_allow(harness, event)

        if t_state.readable and not t_state.has_written_file:
            return _emit_allow(harness, event)

        sync_meta: Dict[str, Any] = {}
        passed, _, _, failures = evaluate_sync_fn(
            project_root=project_root,
            doc_root=doc_root,
            mode=mode,
            cfg=cfg,
            package_dir=None,
            staged=False,
            base_ref=None,
            gate_mode="commit",
            meta=sync_meta,
        )
        if not sync_meta.get("is_pure_docs", True):
            q_ok, _, _, q_failures = run_quality_gates_fn(
                project_root=project_root,
                cfg=cfg,
                gate_mode="commit",
                changed_paths=sync_meta.get("changed_paths"),
                is_pure_docs=False,
                staged_worktree_dirty=False,
                force_run=False,
            )
            failures.extend(q_failures)
            passed = passed and q_ok

        if passed:
            return _emit_allow(harness, event)

        reason = "[GodKey Stop Gate] Commit-mode gate checks failed:\n" + "\n".join(f"- {f}" for f in failures)
        if harness == "antigravity":
            _emit_json({"decision": "continue", "reason": reason})
            return 0
        print(reason, file=sys.stderr)
        return 2

    return _emit_allow(harness, event)


def normalize_doc_root_arg(project_root: Path, doc_root: Optional[str]) -> Optional[str]:
    """Normalize --doc-root to a POSIX relative path without trailing slashes (prevents Windows trailing-backslash quote escaping)."""
    if not doc_root or not doc_root.strip():
        return None
    raw = doc_root.strip().rstrip("/\\")
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        resolved = p.resolve()
        rel = _safe_relative_posix(resolved, project_root.resolve())
        if rel is not None:
            return rel or "."
        return resolved.as_posix().rstrip("/")
    return _norm_posix(raw).rstrip("/")


def _extract_home_relative_suffix(norm_posix: str) -> Optional[str]:
    """Match ~/ , $HOME/ , ${HOME}/ , %USERPROFILE%/ prefixes and return a clean POSIX relative suffix."""
    m = _HOME_PREFIX_RE.match(norm_posix)
    if not m:
        return None
    suffix = m.group(1).lstrip("/")
    return suffix if suffix else None


def _rebase_relative_override(norm_posix: str, project_root: Path, harness: str) -> str:
    """Normalize project-relative `--script-path`: rebase to `.agents/` for Antigravity, anchor with `${CLAUDE_PROJECT_DIR:-.}/` for Claude Code."""
    if (
        not norm_posix
        or norm_posix.startswith(("/", "../", "$", "%", "~"))
        or _WIN_DRIVE_RE.match(norm_posix)
    ):
        return norm_posix
    cleaned = LEADING_DOT_SLASH_RE.sub("", norm_posix)
    if not cleaned:
        return norm_posix
    if harness == "antigravity":
        target = (project_root / cleaned).resolve()
        base_dir = (project_root / ".agents").resolve()
        return os.path.relpath(str(target), str(base_dir)).replace("\\", "/")
    if harness == "claude-code":
        return f"${{CLAUDE_PROJECT_DIR:-.}}/{cleaned}"
    return cleaned


def _build_home_runner_command(py_prefix: str, home_rel: str, tail: str) -> str:
    """Emit a cross-platform Python home-dir runner with zero ~ / %USERPROFILE% / $HOME literals; hex-encodes shell metacharacters."""
    clean_rel = home_rel.replace("\\", "/")
    if _SAFE_HOME_REL_RE.match(clean_rel):
        path_expr = f"'{clean_rel}'"
    else:
        hex_rel = clean_rel.encode("utf-8").hex()
        path_expr = f"bytes.fromhex('{hex_rel}').decode('utf-8')"
    runner = (
        f"import os,runpy,sys;"
        f"p=os.path.join(os.path.expanduser(chr(126)),{path_expr});"
        f"sys.argv=[p]+sys.argv[1:];"
        f"runpy.run_path(p,run_name='__main__')"
    )
    return f'{py_prefix} -c "{runner}" {tail}'


def _format_portable_script_path(
    project_root: Path,
    script_path: Path,
    harness: str,
    script_path_override: Optional[str] = None,
) -> Tuple[str, bool, bool]:
    """Build a team-portable script path, returning (rendered_or_home_suffix, is_home_relative, fell_back_to_abs)."""
    if script_path_override:
        norm = _norm_posix(script_path_override)
        home_rel = _extract_home_relative_suffix(norm)
        if home_rel is not None:
            return home_rel, True, False
        return _rebase_relative_override(norm, project_root, harness), False, False

    resolved = script_path.resolve()
    rel_in_proj = _safe_relative_posix(resolved, project_root.resolve())
    if rel_in_proj is not None:
        if harness == "antigravity":
            # Antigravity runs hooks from <project>/.agents/; relative paths must be anchored to .agents/
            base_dir = (project_root / ".agents").resolve()
            rel = os.path.relpath(str(resolved), str(base_dir)).replace("\\", "/")
            return rel, False, False
        rel = os.path.relpath(str(resolved), str(project_root.resolve())).replace("\\", "/")
        if harness == "claude-code":
            return f"${{CLAUDE_PROJECT_DIR:-.}}/{rel}", False, False
        return rel, False, False

    rel_home = _safe_relative_posix(resolved, Path.home().resolve())
    if rel_home:
        return rel_home, True, False
    return resolved.as_posix(), False, True


def _quote_shell_arg(val: str, harness: str, *, allow_env_prefix: bool = False) -> str:
    """Safely quote a hook CLI argument for the target harness shell while preserving explicit env-var prefixes when allowed."""
    use_posix = (harness == "claude-code") or (os.name != "nt")
    if use_posix:
        if allow_env_prefix:
            m_env = _ENV_VAR_PREFIX_RE.match(val)
            if m_env:
                prefix = m_env.group(1)
                suffix = val[len(prefix) :]
                if any(ch in _POSIX_UNSAFE_DQUOTE_CHARS for ch in suffix):
                    return f'"{prefix}"{shlex.quote(suffix)}'
                return f'"{val}"'
        if any(ch in _POSIX_UNSAFE_DQUOTE_CHARS for ch in val):
            return shlex.quote(val)
        return f'"{val}"'
    return f'"{val}"'


def _extract_win_env_override(norm_posix: str) -> Optional[Tuple[str, str]]:
    """Match non-USERPROFILE Windows env-var prefixes `%VAR%/suffix` and return (var_name, suffix)."""
    m = _WIN_ENV_PREFIX_RE.match(norm_posix)
    if not m:
        return None
    var_name = m.group(1)
    suffix = m.group(2).lstrip("/")
    if not suffix or var_name.upper() == "USERPROFILE":
        return None
    return var_name, suffix


def _build_portable_hex_runner_command(
    py_prefix: str,
    script_str: str,
    harness: str,
    event: str,
    doc_root: Optional[str],
    *,
    is_home_rel: bool = False,
    env_var_name: Optional[str] = None,
) -> str:
    """Emit a cross-OS (Windows cmd / POSIX sh) Python hex runner with zero `$`/`%`/`^`/`'` shell metacharacters."""
    sp_hex = script_str.replace("\\", "/").encode("utf-8").hex()
    if env_var_name:
        p_expr = f"os.path.join(os.environ.get('{env_var_name}',''),bytes.fromhex('{sp_hex}').decode('utf-8'))"
    elif is_home_rel:
        p_expr = f"os.path.join(os.path.expanduser(chr(126)),bytes.fromhex('{sp_hex}').decode('utf-8'))"
    else:
        p_expr = f"bytes.fromhex('{sp_hex}').decode('utf-8')"
    argv_parts = ["p", "'guard'"]
    if doc_root:
        dr_hex = doc_root.encode("utf-8").hex()
        argv_parts.extend(["'--doc-root'", f"bytes.fromhex('{dr_hex}').decode('utf-8')"])
    argv_parts.extend(["'--harness'", f"'{harness}'", "'--event'", f"'{event}'"])
    runner = (
        f"import os,runpy,sys;"
        f"p={p_expr};"
        f"sys.argv=[{','.join(argv_parts)}];"
        f"runpy.run_path(p,run_name='__main__')"
    )
    return f'{py_prefix} -c "{runner}"'


def _build_guard_command(
    project_root: Path,
    script_path: Path,
    harness: str,
    event: str,
    *,
    doc_root: Optional[str] = None,
    portable: bool = False,
    script_path_override: Optional[str] = None,
) -> Tuple[str, bool]:
    fell_back = False
    norm_doc_root = normalize_doc_root_arg(project_root, doc_root)
    doc_flag = f" --doc-root {_quote_shell_arg(norm_doc_root, harness)}" if norm_doc_root else ""
    tail = f"guard{doc_flag} --harness {harness} --event {event}"
    has_win_unsafe_doc = os.name == "nt" and harness == "antigravity" and bool(
        norm_doc_root and any(ch in norm_doc_root for ch in "%^")
    )

    if portable:
        sp_val, is_home_rel, fell_back = _format_portable_script_path(
            project_root, script_path, harness, script_path_override
        )
        win_env = _extract_win_env_override(sp_val) if (script_path_override and not is_home_rel) else None
        if win_env is not None:
            env_name, env_suffix = win_env
            return _build_portable_hex_runner_command(
                "python", env_suffix, harness, event, norm_doc_root, env_var_name=env_name
            ), fell_back
        if harness == "antigravity":
            needs_cross_os_hex = (
                any(ch in _CROSS_OS_UNSAFE_CHARS for ch in sp_val)
                or bool(norm_doc_root and any(ch in _CROSS_OS_UNSAFE_CHARS for ch in norm_doc_root))
            )
            if needs_cross_os_hex:
                return _build_portable_hex_runner_command(
                    "python", sp_val, harness, event, norm_doc_root, is_home_rel=is_home_rel
                ), fell_back
        if is_home_rel:
            return _build_home_runner_command("python", sp_val, tail), fell_back
        return f"python {_quote_shell_arg(sp_val, harness, allow_env_prefix=True)} {tail}", fell_back

    py_raw = str(sys.executable)
    if harness == "claude-code" and os.name == "nt":
        # Claude Code on Windows executes hooks via Git Bash (sh -c): quote forward-slash paths safely
        py_prefix = _quote_shell_arg(_norm_posix(py_raw), harness)
    elif os.name != "nt":
        py_prefix = py_raw if _SAFE_POSIX_UNQUOTED_RE.match(py_raw) else shlex.quote(py_raw)
    else:
        py_token = f'"{py_raw}"' if any(ch in _WIN_CMD_META_CHARS for ch in py_raw) else py_raw
        # Native Windows cmd /c strips outer quotes when a command starts with '"' and has >2 quotes; `call ` prevents truncation
        py_prefix = f"call {py_token}" if (harness == "antigravity" and py_token.startswith('"')) else py_token

    if script_path_override:
        norm_ov = _norm_posix(script_path_override)
        home_rel = _extract_home_relative_suffix(norm_ov)
        if home_rel is not None:
            if has_win_unsafe_doc:
                return _build_portable_hex_runner_command(
                    py_prefix, home_rel, harness, event, norm_doc_root, is_home_rel=True
                ), fell_back
            return _build_home_runner_command(py_prefix, home_rel, tail), fell_back
        win_env = _extract_win_env_override(norm_ov)
        if win_env is not None:
            env_name, env_suffix = win_env
            return _build_portable_hex_runner_command(
                py_prefix, env_suffix, harness, event, norm_doc_root, env_var_name=env_name
            ), fell_back
        target_sp = _rebase_relative_override(norm_ov, project_root, harness)
    else:
        target_sp = _norm_posix(str(script_path)) if (harness == "claude-code" and os.name == "nt") else str(script_path)
    if has_win_unsafe_doc or (os.name == "nt" and harness == "antigravity" and any(ch in target_sp for ch in "%^")):
        return _build_portable_hex_runner_command(
            py_prefix, target_sp, harness, event, norm_doc_root, is_home_rel=False
        ), fell_back
    script_token = _quote_shell_arg(target_sp, harness, allow_env_prefix=bool(script_path_override))
    # Place --doc-root before --harness/--event so the command never ends with a quote
    return f"{py_prefix} {script_token} {tail}", fell_back


def _prepare_antigravity_hooks(
    project_root: Path,
    script_path: Path,
    *,
    doc_root: Optional[str] = None,
    portable: bool = False,
    script_path_override: Optional[str] = None,
    require_archive_approval: bool = False,
) -> Tuple[Path, str, bool]:
    target = project_root / ".agents" / "hooks.json"
    existing: Dict[str, Any] = {}
    if target.is_file():
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Existing `.agents/hooks.json` root is not a JSON object: {target}")
        existing = raw

    cmd_pre_inv, fb1 = _build_guard_command(
        project_root, script_path, "antigravity", "pre-invocation",
        doc_root=doc_root, portable=portable, script_path_override=script_path_override,
    )
    cmd_pre_tool, fb2 = _build_guard_command(
        project_root, script_path, "antigravity", "pre-tool",
        doc_root=doc_root, portable=portable, script_path_override=script_path_override,
    )
    cmd_stop, fb3 = _build_guard_command(
        project_root, script_path, "antigravity", "stop",
        doc_root=doc_root, portable=portable, script_path_override=script_path_override,
    )

    pretool_matcher = ANTIGRAVITY_PRETOOL_WITH_SHELL_MATCHER if require_archive_approval else ANTIGRAVITY_PRETOOL_MATCHER
    existing[ANTIGRAVITY_HOOK_KEY] = {
        "PreInvocation": [{"type": "command", "command": cmd_pre_inv, "timeout": 15}],
        "PreToolUse": [
            {
                "matcher": pretool_matcher,
                "hooks": [{"type": "command", "command": cmd_pre_tool, "timeout": 15}],
            }
        ],
        "Stop": [{"type": "command", "command": cmd_stop, "timeout": 60}],
    }
    serialized = json.dumps(existing, ensure_ascii=False, indent=2) + "\n"
    return target, serialized, (fb1 or fb2 or fb3)


def _is_claude_godkey_handler(handler: object) -> bool:
    if not isinstance(handler, dict):
        return False
    cmd = str(handler.get("command") or "")
    if " guard " in cmd:
        if CLAUDE_MANAGED_TOKEN in cmd:
            return True
        return "--harness claude-code" in cmd and "--event " in cmd
    return "runpy.run_path(" in cmd and "'guard'" in cmd and "'claude-code'" in cmd


def _strip_godkey_guard_handlers(entries: object) -> List[Dict[str, Any]]:
    """Remove only GodKey guard handlers individually while preserving sibling user hooks in the same group."""
    if not isinstance(entries, list):
        return []
    preserved: List[Dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        hooks = entry.get("hooks")
        if not isinstance(hooks, list):
            preserved.append(entry)
            continue
        kept_hooks = [h for h in hooks if not _is_claude_godkey_handler(h)]
        if kept_hooks:
            updated = dict(entry)
            updated["hooks"] = kept_hooks
            preserved.append(updated)
    return preserved


def _prepare_claude_hooks(
    project_root: Path,
    script_path: Path,
    *,
    doc_root: Optional[str] = None,
    portable: bool = False,
    script_path_override: Optional[str] = None,
    require_archive_approval: bool = False,
) -> Tuple[Path, str, bool]:
    target = project_root / ".claude" / "settings.json"
    existing: Dict[str, Any] = {}
    if target.is_file():
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Existing `.claude/settings.json` root is not a JSON object: {target}")
        existing = raw

    hooks_root = existing.get("hooks")
    if not isinstance(hooks_root, dict):
        hooks_root = {}

    cmd_compact, fb1 = _build_guard_command(
        project_root, script_path, "claude-code", "compact-recovery",
        doc_root=doc_root, portable=portable, script_path_override=script_path_override,
    )
    cmd_sub, fb2 = _build_guard_command(
        project_root, script_path, "claude-code", "subagent-start",
        doc_root=doc_root, portable=portable, script_path_override=script_path_override,
    )
    cmd_pre_tool, fb3 = _build_guard_command(
        project_root, script_path, "claude-code", "pre-tool",
        doc_root=doc_root, portable=portable, script_path_override=script_path_override,
    )
    cmd_stop, fb4 = _build_guard_command(
        project_root, script_path, "claude-code", "stop",
        doc_root=doc_root, portable=portable, script_path_override=script_path_override,
    )

    pretool_matcher = CLAUDE_PRETOOL_WITH_SHELL_MATCHER if require_archive_approval else CLAUDE_PRETOOL_MATCHER
    desired: Dict[str, List[Dict[str, Any]]] = {
        "SessionStart": [{"matcher": "compact", "hooks": [{"type": "command", "command": cmd_compact}]}],
        "SubagentStart": [{"hooks": [{"type": "command", "command": cmd_sub}]}],
        "PreToolUse": [{"matcher": pretool_matcher, "hooks": [{"type": "command", "command": cmd_pre_tool}]}],
        "Stop": [{"hooks": [{"type": "command", "command": cmd_stop}]}],
    }

    for ev_name, new_entries in desired.items():
        preserved = _strip_godkey_guard_handlers(hooks_root.get(ev_name))
        hooks_root[ev_name] = preserved + new_entries

    existing["hooks"] = hooks_root
    serialized = json.dumps(existing, ensure_ascii=False, indent=2) + "\n"
    return target, serialized, (fb1 or fb2 or fb3 or fb4)


def install_harness_hooks(
    project_root: Path,
    script_path: Path,
    harness: str,
    *,
    doc_root: Optional[str] = None,
    portable: bool = False,
    script_path_override: Optional[str] = None,
    require_archive_approval: bool = False,
) -> Tuple[List[Path], bool]:
    """Validate all target configs in memory first, then non-destructively write Antigravity / Claude Code hooks."""
    staged: List[Tuple[Path, str]] = []
    fell_back = False
    if harness in ("antigravity", "all"):
        p, content, fb = _prepare_antigravity_hooks(
            project_root,
            script_path,
            doc_root=doc_root,
            portable=portable,
            script_path_override=script_path_override,
            require_archive_approval=require_archive_approval,
        )
        staged.append((p, content))
        fell_back = fell_back or fb
    if harness in ("claude-code", "all"):
        p, content, fb = _prepare_claude_hooks(
            project_root,
            script_path,
            doc_root=doc_root,
            portable=portable,
            script_path_override=script_path_override,
            require_archive_approval=require_archive_approval,
        )
        staged.append((p, content))
        fell_back = fell_back or fb

    written: List[Path] = []
    for target, content in staged:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=str(target.parent),
                prefix=f".{target.name}.",
                suffix=".tmp",
                delete=False,
            ) as tf:
                tf.write(content)
                tmp_path = Path(tf.name)
            os.replace(str(tmp_path), str(target))
            tmp_path = None
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
        written.append(target)
    return written, fell_back
