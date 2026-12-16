#!/usr/bin/env python3
"""GodKey Skill — 编排配置校验与跨 Harness 引擎级硬守卫（Antigravity / Claude Code）。

职责边界：
1. 校验 `.godkey.json` 中的 `orchestration`（默认 `single`、按需 `auto`/`orchestrator` 阈值）与 `guard`（含 `requiredStandards` 与三态 `blockLeadSourceEdits` 开关）；
2. 作为跨宿主 Hook 处理器（`godkey_gate.py guard`）：
   - 压缩恢复：单趟流式检测 `CHECKPOINT` / `compact_boundary` 压缩点并强制重注 GodKey 铁律与必读规范，多次压缩发出止损提示；
   - 写工具前硬阻断：
     * 只读子 Agent（`reviewer` / `explorer`）禁止修改仓内任意文件或全局/外部受保护守卫文件；
     * 受保护守卫/门禁配置与脚本（仓内/全局 `.agents/hooks.json`、`.claude/settings*.json`、`.gemini/**/hooks.json`、`.git/hooks/*`、`.godkey.json` 及项目外部 `skill_root/scripts/*`）子 Agent 硬拒、主会话强制人工确认（Antigravity `force_ask` / Claude Code `ask`）；
     * 未读 `SKILL.md` 及角色必读 `requiredStandards`（或压缩后未重读）禁止改业务源码/关键配置；
     * 按三态 `guard.blockLeadSourceEdits`（默认 `false` / `"orchestrator"` / `true`）精细控制总包改非 `godkey-lead-owned` 业务源码边界；
     * 可选 `guard.requireArchiveApproval`（默认 `false`）：开启并重跑 `install-harness-hooks` 后拦截 Shell 调用 `godkey_gate.py archive`（子 Agent 硬拒、主会话强制人工审批）；
   - 子 Agent 协议强注入：Antigravity 通过 `PreToolUse(invoke_subagent)` `overwrite.Prompt` 硬焊规范路径与角色铁律（支持多工作区防叠层去重与全角色骨架反伪造），Claude Code 通过 `SubagentStart` 注入 `additionalContext`（通用 `general-purpose` 子 Agent 注入中性协议防盲审泄密）；
   - 会话结束门禁：仅当 Git 工作区确实存在未提交变动且本窗口执行过写工具或派发过非只读施工子 Agent 时，复用 `evaluate_sync` + `run_quality_gates` 在 `Stop` 阶段防草率收工（绝不回退扫描 `HEAD~1..HEAD` 误拦只读问答回合）。
3. 提供 `install-harness-hooks` 一键非破坏性安装 Antigravity `.agents/hooks.json` 与 Claude Code `.claude/settings.json`。

纯 Python 3.8+ 标准库，零第三方依赖，与 `godkey_gate.py` 保持单向无环依赖。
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
STANDARDS_DIR_RE = re.compile(r"(?:^|/)06-(?:开发规范|standards)(?:/|$)", re.IGNORECASE)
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
)
GENERIC_AGENT_TYPES: Set[str] = {"", "general-purpose", "general", "default", "self"}
READONLY_AGENT_TYPES: Set[str] = {"explore", "explorer", "plan"}

# 英文关键词全部采用严格词边界正则，杜绝子串误命中（如 simple->impl、device->dev、prefix->fix）
# 高优先级显式审计/盲审身份词（先于施工词判定，防“盲审与测试验收员”因含“测试”被提权为 worker；
# 不含“代码审查”或“audit”等业务模块名词，确保“代码审查模块施工工程师”与“Audit Log Worker”仍判 worker）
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

# 通用类型且 Role 为空/未命中时，从 Prompt 头部精确识别盲审/盲验或只读摸底指令（避免误伤重构审查模块类施工任务）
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
    """仅用于解析 Antigravity transcript 中被二次 JSON 编码的带引号字符串参数。"""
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
    """校验 `.godkey.json` 中的 `orchestration` 配置并返回带默认值的归一化字典。"""
    if raw_orch is None:
        return dict(DEFAULT_ORCHESTRATION)
    if not isinstance(raw_orch, dict):
        raise error_cls(f"配置字段 `orchestration` 必须为 JSON 对象：{cfg_path}")

    unknown = sorted(set(raw_orch.keys()) - ALLOWED_ORCHESTRATION_KEYS)
    if unknown:
        raise error_cls(
            f"配置字段 `orchestration` 包含未知字段：{', '.join(unknown)}"
            f"（允许字段：{', '.join(sorted(ALLOWED_ORCHESTRATION_KEYS))}）：{cfg_path}"
        )

    result = dict(DEFAULT_ORCHESTRATION)
    if "mode" in raw_orch and raw_orch["mode"] is not None:
        mode = raw_orch["mode"]
        if not isinstance(mode, str) or mode not in VALID_ORCHESTRATION_MODES:
            raise error_cls(
                f"配置字段 `orchestration.mode` 无效（允许值：{', '.join(sorted(VALID_ORCHESTRATION_MODES))}）：{cfg_path}"
            )
        result["mode"] = mode

    for int_key in ("autoTriggerFiles", "autoTriggerModules"):
        if int_key in raw_orch and raw_orch[int_key] is not None:
            val = raw_orch[int_key]
            if not _is_int_strict(val) or int(val) < 1:
                raise error_cls(f"配置字段 `orchestration.{int_key}` 必须为 >= 1 的整数：{cfg_path}")
            result[int_key] = int(val)

    if "allowExplorerRecon" in raw_orch and raw_orch["allowExplorerRecon"] is not None:
        val = raw_orch["allowExplorerRecon"]
        if not isinstance(val, bool):
            raise error_cls(f"配置字段 `orchestration.allowExplorerRecon` 必须为布尔值：{cfg_path}")
        result["allowExplorerRecon"] = val

    return result


def _validate_required_standards_list(
    raw_list: object,
    field_label: str,
    cfg_path: Path,
    error_cls: Type[Exception],
) -> List[str]:
    if not isinstance(raw_list, list):
        raise error_cls(f"配置字段 `{field_label}` 必须为相对路径字符串数组：{cfg_path}")
    out: List[str] = []
    seen: Set[str] = set()
    for item in raw_list:
        if not isinstance(item, str) or not item.strip():
            raise error_cls(f"配置字段 `{field_label}` 包含空值或非字符串项：{cfg_path}")
        raw_posix = _norm_posix(item)
        if raw_posix.startswith(("/", "~")) or _WIN_DRIVE_RE.match(raw_posix):
            raise error_cls(f"配置字段 `{field_label}` 必须使用项目内相对路径（禁止绝对路径 `{item}`）：{cfg_path}")
        cleaned = posixpath.normpath(LEADING_DOT_SLASH_RE.sub("", raw_posix))
        if not cleaned or cleaned == "." or cleaned == ".." or cleaned.startswith("../"):
            raise error_cls(f"配置字段 `{field_label}` 包含非法越界路径 `{item}`：{cfg_path}")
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
    """校验 `.godkey.json` 中的 `guard` 引擎硬守卫配置并返回带默认值的归一化字典。"""
    if raw_guard is None:
        return dict(DEFAULT_GUARD)
    if not isinstance(raw_guard, dict):
        raise error_cls(f"配置字段 `guard` 必须为 JSON 对象：{cfg_path}")

    unknown = sorted(set(raw_guard.keys()) - ALLOWED_GUARD_KEYS)
    if unknown:
        raise error_cls(
            f"配置字段 `guard` 包含未知字段：{', '.join(unknown)}"
            f"（允许字段：{', '.join(sorted(ALLOWED_GUARD_KEYS))}）：{cfg_path}"
        )

    result: Dict[str, Any] = dict(DEFAULT_GUARD)
    for key in ("requireSkillRead", "injectSubagentProtocol", "enforceCompactionRecovery", "requireArchiveApproval"):
        if key in raw_guard and raw_guard[key] is not None:
            val = raw_guard[key]
            if not isinstance(val, bool):
                raise error_cls(f"配置字段 `guard.{key}` 必须为布尔值：{cfg_path}")
            result[key] = val

    if "blockLeadSourceEdits" in raw_guard and raw_guard["blockLeadSourceEdits"] is not None:
        val = raw_guard["blockLeadSourceEdits"]
        if isinstance(val, bool):
            result["blockLeadSourceEdits"] = val
        elif isinstance(val, str) and val.strip().lower() == "orchestrator":
            result["blockLeadSourceEdits"] = "orchestrator"
        else:
            raise error_cls(
                f"配置字段 `guard.blockLeadSourceEdits` 必须为布尔值或 \"orchestrator\"：{cfg_path}"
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
                    f"配置字段 `guard.requiredStandards` 包含未知角色键：{', '.join(unknown_roles)}"
                    f"（允许角色：{', '.join(sorted(ALLOWED_REQUIRED_STANDARDS_ROLES))}）：{cfg_path}"
                )
            for rkey in sorted(ALLOWED_REQUIRED_STANDARDS_ROLES):
                if rkey in raw_req and raw_req[rkey] is not None:
                    normalized_req[rkey] = _validate_required_standards_list(
                        raw_req[rkey], f"guard.requiredStandards.{rkey}", cfg_path, error_cls
                    )
        else:
            raise error_cls(
                f"配置字段 `guard.requiredStandards` 必须为路径数组或按角色映射对象：{cfg_path}"
            )
        result["requiredStandards"] = normalized_req if any(normalized_req.values()) else None
    return result


def resolve_required_standards(
    raw_req: Optional[Dict[str, List[str]]],
    project_root: Path,
    doc_root: Optional[Path],
) -> Tuple[Dict[str, List[Tuple[str, str]]], List[str]]:
    """将 `.godkey.json` 声明的 `guard.requiredStandards` 解析为按角色去重保序的 `(展示路径, 归一化路径键)` 与缺失清单。"""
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
    """供 `audit` 子命令打印的编排与引擎硬守卫摘要。"""
    if not cfg:
        return []
    orch = cfg.get("orchestration") or DEFAULT_ORCHESTRATION
    guard = cfg.get("guard") or DEFAULT_GUARD
    lines: List[str] = ["\n--- 编排模式与引擎硬守卫（.godkey.json）---"]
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
    lines.append(f"  guard: {', '.join(guard_parts) if guard_parts else '（全部关闭）'}")
    if isinstance(req_std, dict) and project_root is not None:
        _, missing_std = resolve_required_standards(req_std, project_root, doc_root)
        if missing_std:
            lines.append(f"  ⚠️ guard.requiredStandards 存在未找到的文件（已跳过阻断防死锁，请核对路径）：{', '.join(missing_std)}")
    if guard.get("requireArchiveApproval", False) and project_root is not None:
        stale_hooks = _find_stale_archive_approval_hooks(project_root)
        if stale_hooks:
            lines.append(
                f"  ⚠️ 已开启 guard.requireArchiveApproval，但现有 Hook 未含 Shell 匹配器（{', '.join(stale_hooks)}）；"
                "请重跑 `godkey_gate.py install-harness-hooks` 使其生效。"
            )
    return lines


def _matcher_has_tool(matcher: object, tool_name: str) -> bool:
    if not isinstance(matcher, str) or not matcher.strip():
        return False
    return tool_name in {part.strip() for part in matcher.split("|") if part.strip()}


def _find_stale_archive_approval_hooks(project_root: Path) -> List[str]:
    """结构化解析已安装 Hook 配置，检查 godkey-guard 的 PreToolUse matcher 是否已含 Shell 工具。"""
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
    """兼容 Antigravity `transcript.jsonl`（snake_case / camelCase）与 Claude Code `transcript_path` 提取工具调用。"""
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
    # 相对路径优先按 Agent 真实 cwd 解析，不存在时兼容回退 project_root（应对轨迹中早先在项目根读取的记录）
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
        "代码规范.md",
        "coding-standards.md",
        "03-开发规范.md",
        "03-standards.md",
    }:
        return True
    for norm in norm_candidates:
        if STANDARDS_DIR_RE.search(norm):
            return True
    if doc_root is not None:
        dr_norm = _norm_posix(str(doc_root.resolve())).lower()
        res_norm = _norm_posix(str(resolved)).lower()
        for sub in ("06-开发规范", "06-standards", "03-开发规范.md", "03-standards.md"):
            target = f"{dr_norm}/{sub}"
            if res_norm == target or res_norm.startswith(f"{target}/"):
                return True
    return False


def _detect_subagent_role_from_initial_record(obj: Dict[str, Any], text: str) -> Optional[str]:
    """仅从 Antigravity 子 Agent 首条 SYSTEM_MESSAGE 识别角色，防止主会话用户粘贴文本误锁死。"""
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
    """统一解析显式角色短语：身份名词（Worker/Developer/Reviewer/盲审员）与变更动词、裸业务领域词解耦分层判定。"""
    if not phrase:
        return None
    has_ro = bool(_READONLY_ROLE_RE.search(phrase))
    # 1) 只读标记 + 审查/摸底词 -> 明确只读身份（允许 `Read-Only Mode Worker` / `只读角色守卫施工员` 等无审查词的施工身份进入下一步）
    if has_ro:
        if _matches_explicit_review_role(phrase) or _matches_review_role(phrase):
            return "reviewer"
        if _matches_explorer_role(phrase):
            return "explorer"
    # 2) 纯施工身份名词（Worker/Developer/Engineer/施工员/工程师等）优先于领域修饰词
    if _matches_worker_agent_noun(phrase):
        return "worker"
    # 3) 显式盲审/审查员身份优先于变更动词与测试词（保证 Refactor Code Reviewer / 重构盲审员 / 盲审与测试验收员稳判 reviewer）
    if _matches_explicit_review_role(phrase):
        return "reviewer"
    # 4) 变更动词与测试身份（Fix audit log bug / Add billing plan / Implement code review UI 等）
    if _matches_action_worker(phrase) or _matches_test_worker_role(phrase):
        return "worker"
    # 5) 裸只读词 / 裸审查与探索词（仅在允许裸领域回退时命中，确保 `Role="Billing Plan"` 不压过 Prompt 中的 `角色：独立施工者`）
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
    # 词序无关组合：任意审查/审计动词或名词 + 只读/禁改/冻结约束
    return _matches_research_review(text) and bool(_PROMPT_READONLY_MARKER_RE.search(text))


def _matches_prompt_readonly_explore(text: str) -> bool:
    return bool(_PROMPT_READONLY_EXPLORE_ASCII_RE.search(text)) or bool(_PROMPT_READONLY_EXPLORE_ZH_RE.search(text))


def _extract_prompt_declared_role(prompt: str) -> Optional[str]:
    """提取派单前 3 条非空行中的显式 `角色：...` / `Role: ...` 身份声明行（兼容 Markdown 列表与加粗前缀）。"""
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
    """仅截取派单开头 1-2 行身份定义句，避免任务正文/验收说明里的业务词误杀施工 Worker。"""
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
    """结合显式 TypeName、词边界 Role、派单显式 `角色/Role` 行与开头身份句判定子 Agent 角色。"""
    role_text = role.strip()
    type_low = type_name.strip().lower()
    decl_role = _extract_prompt_declared_role(prompt)
    opening = _opening_prompt_lines(prompt)

    # 1) 显式只读类型优先锁定只读，绝不被 Role 中的普通业务词提权为 worker
    if type_low in READONLY_AGENT_TYPES:
        return "explorer"
    if type_low == "research":
        if _matches_explicit_review_role(role_text) or _matches_review_role(role_text):
            return "reviewer"
        # 显式声明 Explorer/摸底 Role 时不被 Prompt 中普通动词（如 verify/review）误翻为 reviewer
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

    # 2) 先检查 Role 中的显式身份/动作词（不采信裸领域词，避免 `Role="Billing Plan"` 压过 Prompt 显式 `角色：独立施工者`）
    inferred_role_strict = _classify_identity_phrase(role_text, allow_bare_domain=False)
    if inferred_role_strict is not None:
        return inferred_role_strict

    # 3) 通用类型下优先采信派单首部显式 `角色：...` / `Role: ...` 声明行
    if type_low in GENERIC_AGENT_TYPES and decl_role:
        inferred_decl = _classify_identity_phrase(decl_role, allow_bare_domain=True)
        if inferred_decl is not None:
            return inferred_decl

    # 4) 回退检查 Role 中的裸审查/探索领域词（如 `Role="PR Review"` / `"代码审查"` / `"Explore"`）
    inferred_role_bare = _classify_identity_phrase(role_text, allow_bare_domain=True)
    if inferred_role_bare is not None:
        return inferred_role_bare

    # 5) 通用类型且无显式角色声明时：核验开头身份句、首行代码修改祈使句与只读盲审/摸底特征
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
    """单趟流式扫描会话 JSONL 轨迹，定位最近压缩点、子 Agent 角色与本窗口读写状态。"""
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

            # 在出现首条真实用户/模型对话前检测 Antigravity SYSTEM_MESSAGE 或 Claude 通用子 Agent 首条派单角色
            if state.subagent_role is None and not seen_non_system_turn and non_empty_seen <= 20:
                detected = _detect_subagent_role_from_initial_record(obj, text)
                if detected:
                    state.subagent_role = detected
                # 仅对 Claude Code 通用类型（general-purpose 等）子 Agent 独立轨迹跳过 isMeta/<system-reminder> 识别只读角色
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
                # Claude Code 单次压缩会连续写入 compact_boundary + isCompactSummary 两条记录，合并为 1 次压缩计数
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
                # 保留会话级变更事实 state.has_written_file：改码后发生压缩再收工正是 Stop 门禁最需兜底的场景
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
                    # 编排模式下 Lead 派发非只读/非媒体类 Worker 写源码，也计为本窗口执行过变更动作
                    sub_type = _unwrap_transcript_arg_str(tool_args.get("TypeName") or tool_args.get("subagent_type"))
                    if sub_type.lower() not in SKIP_SUBAGENT_TYPES:
                        sub_role = _unwrap_transcript_arg_str(tool_args.get("Role") or tool_args.get("description"))
                        sub_prompt = _unwrap_transcript_arg_str(tool_args.get("Prompt") or tool_args.get("prompt"))
                        if classify_subagent_role(sub_role, sub_type, sub_prompt) == "worker":
                            state.has_written_file = True

    return state


def _iter_non_fenced_lines(content: str) -> List[str]:
    """按 CommonMark 围栏规则剥离 Markdown 代码块（匹配围栏字符与长度，防 4 反引号/~~~ 嵌套提前闭合）。"""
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
            # CommonMark 闭合围栏仅允许 0-3 个前导空格（排除 4 空格缩进代码块与 Tab 缩进）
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
    """读取当前活跃功能包中的编排模式标记、总包专属合并文件白名单与项目核心规范路径。"""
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
            plan_file = pkg / "01-方案.md"
            if not plan_file.is_file():
                plan_file = pkg / "01-plan.md"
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

    for rel_cand in ("06-开发规范", "03-开发规范.md", "06-standards", "03-standards.md"):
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
    """将路径归一化为小写无尾斜杠 POSIX 键，统一兼容 Windows 与 macOS APFS 大小写不敏感文件系统。"""
    return _norm_posix(str(p)).lower().rstrip("/")


def _safe_relative_posix(
    child: Path,
    parent: Path,
    *,
    case_insensitive: Optional[bool] = None,
) -> Optional[str]:
    """返回 child 相对 parent 的 POSIX 路径；在 Windows/macOS 大小写不敏感平台支持大小写无关前缀匹配并保留原始段名。"""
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
    """不解引用符号链接/目录联接，计算目标的词法绝对路径。"""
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
    """不解引用符号链接计算目标相对 project_root 的词法 POSIX 路径（防止仓内符号链接指向仓外绕过守卫保护）。"""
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
    """收集 `.gemini/hooks.json` 及 `.gemini/<subdir>/hooks.json` 的解引用键（兼容 symlink/NTFS junction，不递归 brain 等大目录）。"""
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
    """轻量解析 Git 配置文件 [core] hooksPath，保护自定义钩子目录（如 .githooks/）不被静默篡改。"""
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
    """识别禁止子 Agent 篡改、且主会话修改须强制人工确认的仓内、全局、Worktree、符号链接/联接及外部守卫/门禁配置与脚本。"""
    if target_path is None:
        return False
    try:
        resolved = target_path.resolve()
    except OSError:
        resolved = target_path
    resolved_key = _path_key(resolved)
    lex_key = _path_key(raw_target_lex) if raw_target_lex is not None else None

    # 独立校验 doc_root/.godkey.json，绝不依赖 rel_posix 是否为 None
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

    # 独立解引用校验仓内固定受保护路径、.gemini 子目录 hooks、Git config/hooks（含 Worktree 与自定义 core.hooksPath），免疫符号链接/联接绕过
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

    # 同步保护用户主目录下的全局宿主 Hook 与 Git 配置（兼容 ~/.gemini/**/hooks.json 符号链接/NTFS 目录联接及全局 core.hooksPath）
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

    # 保护项目外部安装的 godkey-skill/scripts/* 守卫脚本本身（开发 godkey-skill 自身仓库时不受影响）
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
    """判断待编辑目标是否属于项目内源码/关键配置文件（文档、Markdown 与项目外产物放行）。"""
    if target_path is None or rel_posix is None:
        return False

    parts_low = [part.lower() for part in Path(rel_posix).parts]
    if parts_low and parts_low[0] in {".agents", ".claude", ".git"}:
        return False

    if doc_root is not None:
        try:
            dr_res = doc_root.resolve()
            # 当 --doc-root 指向项目根目录本身时仅豁免 changesDir 与静态文档层（不整仓豁免）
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
        # 仅当 .txt 显式命中 codePathHints 构建/依赖清单（如 requirements*.txt、CMakeLists.txt）时纳入源码门禁
        if suffix == ".txt" and _matches_code_hints(rel_posix, cfg):
            return True
        return False
    return _matches_code_hints(rel_posix, cfg)


def _resolve_effective_subagent_role(
    harness: str,
    data: Dict[str, Any],
    t_state: TranscriptState,
) -> Optional[str]:
    """统一识别当前会话是否属于子 Agent（兼容 Antigravity 首行系统消息与 Claude Code `agent_id`/`agent_type`）。"""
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
    for name in ("01-方案.md", "01-plan.md"):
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
        return "、".join(disp for disp, _ in req)
    if pkg_ctx.standards_paths:
        return "、".join(pkg_ctx.standards_paths)
    return "项目核心编码与测试规范"


def _candidate_skill_roots(skill_root: Path) -> List[Path]:
    """返回当前 skill_root 及同仓兄弟语言目录（zh/en），使跨语言多工作区去重生效。"""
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
    """严格校验由本机 GodKey Hook 注入的完整权威协议块（覆盖 worker/reviewer/explorer 及 zh/en 跨仓），返回 (role, header, rest_body)。"""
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
    """判断原始派单正文是否显式指向当前工作区（带严格路径/词边界，避免 `--doc-root .` 与短词子串误劫持）。"""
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
        # --doc-root . 时 doc_root == project_root，跳过 doc_root.name 以免退化为项目名裸子串误命中
        if doc_res != proj_res:
            doc_rel = _safe_relative_posix(doc_res, proj_res)
            dname = (doc_rel or doc_root.name).lower()
            if dname not in {"doc", "docs", "."} and len(dname) >= 3:
                if re.search(rf"(?<![a-z0-9_.-]){re.escape(dname)}(?:/|(?![a-z0-9_.-]))", body_norm):
                    return True
    return False


def _existing_plan_workspace_mentioned(ex_header: str, rest_body: str) -> bool:
    """判断前序工作区注入头中的活跃方案所属工作区是否也在原始派单正文中被显式提及。"""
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
    """按子 Agent 角色生成精准硬协议头（盲审与中性通用角色绝不泄露活跃施工方案路径）。"""
    skill_md = _norm_posix(str((skill_root / "SKILL.md").resolve()))
    dev_ref = _norm_posix(str((skill_root / "references" / "开发流程.md").resolve()))
    review_ref = _norm_posix(str((skill_root / "references" / "代码审查.md").resolve()))
    orch_ref = _norm_posix(str((skill_root / "references" / "统领编排模式.md").resolve()))
    std_str = _standards_display_for_role(role_kind, pkg_ctx)
    read_verb = "Read" if harness == "claude-code" else "read_file"

    if role_kind == "reviewer":
        return (
            "[GODKEY-SUBAGENT-ROLE: reviewer]\n"
            "【GodKey 独立盲审/盲验硬协议（由引擎 Hook 自动注入，不可忽略）】\n"
            f"1. 首轮必须先用 {read_verb} 逐篇通读项目必读规范（{std_str}）与审查流程（{review_ref}），以 `显式规范 > 框架真实约束 > 合法既有范式` 为唯一标尺；\n"
            "2. 你处于绝对只读与代码冻结验收角色：严禁修改项目内任何文件、严禁边测边打补丁；\n"
            "3. 严禁轻信上游口头“全部通过/0 违规”声明，严禁被预设焦点清单带偏而放过架构归属越界、跨领域事实源脱节或直接照搬临时原型结构；\n"
            "4. 重点揪出：架构/归属越界、看报错样本硬凑词表/特例补丁、伪拆分、测试作弊、生产迁就测试后门、历史破窗照抄；\n"
            "5. 反报喜汇报格式：先列全部残余缺陷（精确 `文件:行号` + 条款证据）与未覆盖盲区，最后列通过项；仅 P0/P1 阻断放行，P2/P3 不触发新一轮全仓复审。\n"
            "--- 以下为本次任务具体输入 ---"
        )

    if role_kind == "explorer":
        return (
            "[GODKEY-SUBAGENT-ROLE: explorer]\n"
            "【GodKey 只读摸底硬协议（由引擎 Hook 自动注入，不可忽略）】\n"
            f"1. 请先用 {read_verb} 读取项目必读规范（{std_str}）建立权威层级标尺（`显式规范 > 框架真实约束 > 合法既有范式`）；\n"
            "2. 你仅执行只读源码摸底，严禁修改任何文件或擅自下设计结论；\n"
            "3. 输出必须严格给出四类清单（直接改动候选 / 上游调用方 / 下游依赖与基类接口 / 合规范式与历史破窗警示），每项附精确 `文件:行号` 与关键签名证据，未读过的文件严禁凭猜测编造。\n"
            "--- 以下为本次任务具体输入 ---"
        )

    if role_kind == "generic":
        return (
            "【GodKey 子 Agent 通用硬协议（由引擎 Hook 自动注入，不可忽略）】\n"
            f"1. 动手前必须先用 {read_verb} 亲自逐篇通读 GodKey Skill（{skill_md}）与项目必读规范（{std_str}）；\n"
            "2. 严格遵守派单授予的角色权限：只读审查/摸底任务严禁改任何文件；施工任务严守文件白名单，禁改静态文档、禁调 `godkey_gate.py new/move/archive`、禁起临时批次/波次过程文件；\n"
            "3. 反偷懒与纠偏铁律：严禁照抄历史破窗、严禁把临时原型/实验脚本结构直接搬入生产、严禁看报错样本凑特例补丁、严禁伪拆分与测试作弊；若派单方案本身违背显式规范须立即停机拒写并上报；\n"
            "4. 反报喜回传：先列残余缺陷、风险与未覆盖盲区，再列通过/完成项，附实际命令与原始输出。"
        )

    plan_p = _find_single_active_plan(pkg_ctx)
    active_plan_hint = f"\n   当前活跃方案：{_norm_posix(str(plan_p.resolve()))}" if plan_p is not None else ""
    return (
        "[GODKEY-SUBAGENT-ROLE: worker]\n"
        "【GodKey 施工子 Agent 硬协议（由引擎 Hook 自动注入，不可忽略）】\n"
        f"1. 写第一行代码或测试前，**必须先用 {read_verb} 亲自逐篇通读** GodKey Skill（{skill_md}）、项目必读规范（{std_str}），"
        f"并核对相关开发/编排流程（{dev_ref} | {orch_ref}）；未读齐必读规范直接写码将被硬门禁拦截；{active_plan_hint}\n"
        "2. 严守白名单与长期模块归位：严禁改清单外文件，严禁按批次/波次/工单起临时过程代码或测试文件，严禁越权调用 `godkey_gate.py new/move/archive` 或改静态真相文档；\n"
        "3. 反偷懒与反样本过拟合铁律：严禁照抄历史破窗，严禁把临时原型/实验脚本结构直接照搬为生产架构，严禁为刷绿报错样本硬塞词表/特例补丁，严禁伪拆分、测试作弊与生产测试后门；\n"
        "4. 纠偏停机义务：若发现派单方案本身违背项目显式规范、跨领域硬拷贝事实源或覆盖不了真实根因，必须立即停机拒写并携违规条款上报总包重设计，绝不盲从错方案硬写；\n"
        "5. 反报喜回传：交付必须附改动文件清单、实跑验证命令与原始输出，先列遗留风险/未覆盖项再列完成项。\n"
        "--- 以下为本次派单具体内容 ---"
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

    # 只读盲审与只读摸底子 Agent 压缩恢复绝不泄露活跃功能包名、01-方案.md 或 02-进展.md
    if effective_role == "reviewer":
        review_ref = _norm_posix(str((skill_root / "references" / "代码审查.md").resolve()))
        return (
            f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
            "【GodKey 独立盲审上下文压缩强制恢复铁律】检测到只读盲审会话刚刚发生上下文压缩，旧上下文中的规范细节已丢失。\n"
            "继续审查/验收前，必须立即执行：\n"
            f"1. 用 {read_verb} 逐篇重新读取项目必读规范（{std_str}）与审查流程（`{review_ref}`）；\n"
            "2. 严守绝对只读与代码冻结纪律：严禁修改项目内任何文件、严禁边测边打补丁、严禁轻信上游“已全绿”口头结论；\n"
            "3. 坚持反报喜格式（先列残余缺陷与未覆盖盲区、最后列通过项），仅 P0/P1 阻断放行。"
        )

    if effective_role == "explorer":
        return (
            f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
            "【GodKey 只读摸底上下文压缩强制恢复铁律】检测到只读摸底会话刚刚发生上下文压缩，旧上下文中的规范细节已丢失。\n"
            "继续摸底前，必须立即执行：\n"
            f"1. 用 {read_verb} 重新读取项目必读规范（{std_str}）以保持权威层级标尺；\n"
            "2. 严守只读边界：严禁修改任何文件或擅自下设计结论；\n"
            "3. 输出四类文件清单并附精确 `文件:行号` 证据，未读过的文件严禁凭记忆编造。"
        )

    skill_md = _norm_posix(str((skill_root / "SKILL.md").resolve()))
    if effective_role == "generic":
        return (
            f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
            "【GodKey 子 Agent 通用上下文压缩强制恢复铁律】检测到通用子 Agent 会话刚刚发生上下文压缩，旧上下文中的规范细节已丢失。\n"
            "继续当前任务前，必须立即执行：\n"
            f"1. 用 {read_verb} 逐篇重新读取 GodKey Skill（`{skill_md}`）与项目必读规范（{std_str}）；\n"
            "2. 严守初始派单授予的角色权限：若为只读盲审/盲验/摸底任务严禁改任何文件；若为施工任务严守文件白名单、禁改静态文档与功能包状态目录；\n"
            "3. 严禁看报错样本凑词表/特例补丁、严禁伪拆分与测试作弊、严禁报喜藏忧。"
        )

    orch_ref = _norm_posix(str((skill_root / "references" / "统领编排模式.md").resolve()))
    pkg_names = ", ".join(p.name for p in pkg_ctx.active_packages) if pkg_ctx.active_packages else "（当前无活跃功能包）"
    if effective_role == "worker":
        return (
            f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
            "【GodKey 施工子 Agent 上下文压缩强制恢复铁律】检测到施工子 Agent 会话刚刚发生上下文压缩，旧上下文中的规范细节已丢失。\n"
            "继续任何代码改动前，必须立即执行：\n"
            f"1. 用 {read_verb} 同时重新读取 GodKey Skill（`{skill_md}`）与项目必读规范（{std_str}）（未全重读将被 PreToolUse 硬拦截）；\n"
            f"2. 重新读取当前活跃功能包（{pkg_names}）的 `01-方案.md` 与 `02-进展.md` 核对白名单与设计契约；\n"
            "3. 严禁越权改白名单外文件/静态文档或调用 `godkey_gate.py new/move/archive`，严禁看报错样本凑词表/特例补丁，严禁报喜藏忧。"
        )

    lead_req_hint = (
        f"以及项目必读规范（{std_str}）"
        if pkg_ctx.required_standards_by_role.get("lead")
        else ""
    )
    lead_locked_hint = (
        "已开启 `blockLeadSourceEdits` 硬锁，严禁总包直接编辑非 `godkey-lead-owned` 业务源码，请交隔离 Worker 施工并复用热上下文返工"
        if (block_lead_mode is True or block_lead_mode == "orchestrator")
        else "大块实现交隔离 Worker 并复用热上下文返工；仅单点收口微调可直接收尾"
    )
    orch_hint = (
        f"\n- 当前活跃编排模式包：{', '.join(pkg_ctx.orchestrator_packages)}（{lead_locked_hint}）"
        if pkg_ctx.orchestrator_packages and effective_role is None
        else ""
    )
    multi_compact_hint = (
        f"\n- ⚠️ 压缩止损提醒：本会话已累计发生 {compaction_count} 次上下文压缩，长会话注意力会持续衰减；"
        "严禁因上下文过载或急于收尾而把已复现缺陷降级成待办并抢跑 `godkey_gate.py archive`——"
        "若无法在本会话清零全部实测缺陷，应停在 `02-进行中/` 记录完整交接点并提示用户新开干净会话续办。"
        if compaction_count >= 2 and effective_role is None
        else ""
    )
    return (
        f"[GODKEY-COMPACT-RECOVERY:{checkpoint_id}]\n"
        "【GodKey 上下文压缩强制恢复铁律】检测到会话刚刚发生上下文压缩，旧上下文中的规范细节已丢失。\n"
        "继续任何代码改动前，必须立即执行：\n"
        f"1. 用 {read_verb} 重新读取 `{skill_md}`{lead_req_hint} 及当前阶段对应的 `references/` 子流程（含 `{orch_ref}`）；\n"
        f"2. 重新读取活跃功能包（{pkg_names}）的 `01-方案.md` 与 `02-进展.md`；{orch_hint}{multi_compact_hint}\n"
        "3. 严禁未重读规范直接改码（将被 PreToolUse 硬拦截）、严禁看报错样本凑词表/特例补丁、严禁边测边打补丁、严禁带未修缺陷抢跑 `archive` 或甩黑盒 A/B 按钮。"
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
    """结合 CLI 参数、`--doc-root` 与 Hook stdin 的 `cwd`/`workspacePaths` 精确定位项目根目录。"""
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
                # 记录首个配置异常目录，若后续未命中有效项目则返回该目录以触发上层 stderr 告警
                if first_error_root is None:
                    first_error_root = cur
            if (cur / ".git").exists() or cur.parent == cur:
                break
            cur = cur.parent

    if first_error_root is not None:
        return first_error_root
    return candidates[0] if candidates else cwd_now


def _working_tree_has_uncommitted_changes(project_root: Path) -> bool:
    """检测 Git 工作区是否存在未提交改动（工作区干净时 Stop Hook 绝不回退扫描 HEAD~1..HEAD）。"""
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
    """精确校验目标路径是否位于宿主声明的会话 Artifact 目录内（供只读子 Agent 仅限豁免非受保护产物）。"""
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
    """解析当前会话真实轨迹，返回 (transcript_path, is_claude_subagent_transcript, transcript_missing)。"""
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
                # 宿主显式传入了 transcript_path 但子轨迹尚未落盘 -> fail-closed 拦截首轮偷写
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
    """提取首个非空字符串参数（避免 `Path: ""` 遮蔽后续有效别名 `TargetFile`）。"""
    for key in keys:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _is_escaped_quote_in_dquote(text: str, pos: int) -> bool:
    """判断双引号内的 `\\"` 是否为转义引号；若紧接分隔符/行尾（如 Windows 目录 `"C:\\dir\\" && ...`）则视作闭合引号。"""
    if pos + 1 >= len(text) or text[pos] != "\\" or text[pos + 1] != '"':
        return False
    return not bool(_WIN_TRAILING_BS_CLOSE_RE.match(text[pos + 2 :]))


def _split_shell_segments(cmd: str) -> List[str]:
    """按未落入引号内的 && / || / ; / | / 换行 切分 Shell 子命令，兼容 Windows 尾随反斜杠引号与 `python -c` 内部 `;`。"""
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
    """提取单引号外 `$(...)`、反引号及未加引号 `(...)` 子表达式内的子命令（双引号内正确跟踪 `in_double`，防撇号干扰）。"""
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
    """引号感知 Shell 词法切分，返回去外层引号后的参数 token 列表。"""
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
    """基于引号感知词法与嵌套命令替换判定是否执行 `godkey_gate.py archive`（防绕过且避免误报普通命令）。"""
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

        # 3) 常见 Shell 包装器（bash -c / sh -c / cmd /c / pwsh -Command）递归解包核验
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

        # 4) Python -c 内联执行检查（兼容多环境变量前缀及无空格 `-c"..."`）
        has_py = any(_PY_INTERP_BASENAME_RE.match(_token_basename(t.lstrip("&"))) for t in tokens)
        if has_py:
            for idx, tok in enumerate(tokens):
                if tok == "-c" and idx + 1 < len(tokens) and _inline_py_invokes_archive(tokens[idx + 1]):
                    return True
                if tok.startswith("-c") and len(tok) > 2 and _inline_py_invokes_archive(tok[2:]):
                    return True

        # 5) 直接脚本调用 / `python -m godkey_gate archive` / 变量展开调用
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
    """统一跨 Harness 硬守卫入口。返回进程退出码。"""
    data = payload if payload is not None else _read_stdin_payload()
    project_root = _resolve_project_root(cli_project_root, explicit_doc_root, data, discover_fn)

    try:
        mode, doc_root, cfg, _ = discover_fn(project_root, explicit_doc_root)
    except Exception as exc:
        print(f"⚠️ [godkey-guard] 配置加载失败，暂跳过拦截：{exc}", file=sys.stderr)
        return _emit_allow(harness, event)

    # 仅在已启用 GodKey（full / lite）的正式项目中介入；非 GodKey 项目 0 干扰直接放行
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

    # ------------------------------------------------------------------
    # 1. Compaction recovery: Antigravity PreInvocation / Claude SessionStart(compact)
    # ------------------------------------------------------------------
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

    # ------------------------------------------------------------------
    # 2. Claude Code SubagentStart: inject mandatory subagent protocol
    # ------------------------------------------------------------------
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

    # ------------------------------------------------------------------
    # 3. PreToolUse: subagent prompt injection + file write hard gate
    # ------------------------------------------------------------------
    if event == "pre-tool":
        tool_name, tool_args = _extract_pre_tool_info(harness, data)
        tlow = tool_name.lower()

        if tlow in SHELL_TOOL_NAMES:
            raw_cmd = _non_empty_str(tool_args, "CommandLine", "command", "cmd")
            if _is_godkey_archive_command(raw_cmd):
                if effective_role is not None:
                    deny_msg = (
                        f"【GodKey 硬门禁】子 Agent（{effective_role}）严禁越权执行 `godkey_gate.py archive` 归档功能包！"
                    )
                    if harness == "antigravity":
                        _emit_json({"decision": "deny", "reason": deny_msg})
                        return 0
                    print(deny_msg, file=sys.stderr)
                    return 2
                if guard_cfg.get("requireArchiveApproval", False):
                    ask_msg = (
                        "【GodKey 归档人工审批】当前项目已开启 `guard.requireArchiveApproval`，"
                        "执行 `godkey_gate.py archive` 归档功能包须经用户显式确认（请核实实测与盲验缺陷已全部清零）。"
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
            # 先剥离前序工作区已注入的完整权威协议块再做角色分类，防止前序协议正文把原始首行角色声明挤出检测窗口
            existing_auth = _extract_authentic_injected_block(stripped, skill_root)
            raw_dispatch_body = (
                existing_auth[2] if existing_auth is not None else LEADING_ROLE_TAG_RE.sub("", orig_prompt)
            )
            role_kind = classify_subagent_role(role_str, type_name, raw_dispatch_body)

            # 只读子 Agent（reviewer / explorer）严禁派发可写 worker 子 Agent 绕过只读与代码冻结锁；
            # Claude Code 下子轨迹不含父工具 description，通用类型必须仅按原始派单正文核验，防止 description 伪装提权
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
                        f"【GodKey 硬门禁】当前子 Agent 角色为只读（{effective_role}），"
                        "严禁派发可写施工（worker）子 Agent 绕过只读与代码冻结限制！"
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

                # 1) 完整匹配当前工作区权威协议头 -> 直接幂等放行
                if stripped.startswith(header):
                    return _emit_allow(harness, event)

                # 2) 多工作区并开防双注入：已命中前序工作区完整权威协议块
                if existing_auth is not None:
                    ex_role, ex_header, rest_body = existing_auth
                    if ex_role == role_kind:
                        # 仅当原始派单正文显式指向当前工作区时才替换为当前仓精确协议头；
                        # 仅当前序活跃方案所属工作区同样在正文中被显式提及、且当前仓无活跃包时，才避免降级活跃方案
                        curr_targets = _prompt_mentions_workspace(rest_body, project_root, doc_root)
                        ex_has_active = ("当前活跃方案：" in ex_header) or ("Active plan:" in ex_header)
                        ex_plan_targeted = (
                            _existing_plan_workspace_mentioned(ex_header, rest_body) if ex_has_active else False
                        )
                        would_downgrade_active = ex_has_active and ex_plan_targeted and not pkg_ctx.active_packages
                        if curr_targets and not would_downgrade_active:
                            _emit_json({"decision": "allow", "overwrite": {"Prompt": f"{header}\n\n{rest_body}"}})
                            return 0
                        return _emit_allow(harness, event)
                    # 防御兜底：即使角色发生变化也基于已剥离旧协议头的 rest_body 覆写，杜绝双层叠层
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
            display_target = rel_posix if rel_posix is not None else (lexical_rel or raw_target or "<未解析目标路径>")

            # Check A (置顶): 只读子 Agent 无条件禁止修改任何文件（仅放行宿主 artifactDirectoryPath 内非受保护产物）
            if effective_role in ("reviewer", "explorer") and (is_protected or not _is_inside_artifact_dir(target_path, data)):
                deny_msg = (
                    f"【GodKey 硬门禁】当前子 Agent 角色为只读（{effective_role}），"
                    f"严禁修改任何文件（`{display_target}`）或边测边打补丁！请只输出证据与问题清单交回总包。"
                )
                if harness == "antigravity":
                    _emit_json({"decision": "deny", "reason": deny_msg})
                    return 0
                print(deny_msg, file=sys.stderr)
                return 2

            # Check A2: 保护仓内及全局守卫/门禁配置文件，严防子 Agent 篡改或主会话静默自毁守卫
            if is_protected:
                if effective_role is not None:
                    deny_msg = (
                        f"【GodKey 硬门禁】子 Agent（{effective_role}）严禁修改门禁/守卫配置文件 `{display_target}`！"
                    )
                    if harness == "antigravity":
                        _emit_json({"decision": "deny", "reason": deny_msg})
                        return 0
                    print(deny_msg, file=sys.stderr)
                    return 2
                ask_msg = f"【GodKey 守卫保护】修改门禁/Hook 配置文件 `{display_target}` 须经用户显式确认，不自动放行。"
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
                "派发隔离上下文 Worker 子 Agent 施工"
                if harness == "claude-code"
                else "通过 `invoke_subagent` 派发隔离上下文 Worker 施工"
            )

            # Check B: Missing SKILL.md / requiredStandards read (or missing post-compaction re-read / explicit transcript not yet flushed)
            if guard_cfg.get("requireSkillRead", True) and (t_state.readable or transcript_missing):
                if effective_role == "worker":
                    missing_parts: List[str] = []
                    if not t_state.has_read_skill:
                        missing_parts.append(f"`{skill_md_str}`")
                    req_worker = pkg_ctx.required_standards_by_role.get("worker") or []
                    if req_worker:
                        missing_std = _missing_required_standards("worker", pkg_ctx, t_state)
                        if missing_std:
                            missing_parts.append(f"必读项目规范（{'、'.join(missing_std)}）")
                    elif pkg_ctx.standards_paths and not t_state.has_read_standards:
                        missing_parts.append(f"项目规范（{'、'.join(pkg_ctx.standards_paths)}）")
                    if missing_parts:
                        deny_reason = (
                            f"【GodKey 硬门禁】施工子 Agent（Worker）写代码前必须先亲自 {read_verb} 逐篇通读 "
                            f"{' 与 '.join(missing_parts)}，严禁漏读规范直接修改 `{rel_posix}`。"
                        )
                else:
                    req_lead = pkg_ctx.required_standards_by_role.get("lead") or []
                    missing_lead_std = _missing_required_standards("lead", pkg_ctx, t_state) if req_lead else []
                    if not t_state.has_read_skill:
                        if t_state.last_checkpoint_line > 0:
                            std_tail = f" 及必读规范（{'、'.join(missing_lead_std)}）" if missing_lead_std else ""
                            deny_reason = (
                                "【GodKey 硬门禁】检测到上下文压缩（CHECKPOINT）后尚未重读 GodKey Skill！"
                                f"禁止直接修改源码 `{rel_posix}`。请先 {read_verb} 重读 `{skill_md_str}`{std_tail} 与当前活跃功能包 `01-方案.md` / `02-进展.md`。"
                            )
                        else:
                            std_tail = f" 与必读规范（{'、'.join(missing_lead_std)}）" if missing_lead_std else ""
                            deny_reason = (
                                "【GodKey 硬门禁】当前正式项目已接入 `.godkey.json`，但本会话尚未读取 GodKey Skill！"
                                f"禁止跳过流程直接修改源码 `{rel_posix}`。请先 {read_verb} 读取 `{skill_md_str}`{std_tail} 并执行 `godkey_gate.py audit`。"
                            )
                    elif missing_lead_std:
                        compact_note = "（上下文压缩后须重新通读）" if t_state.last_checkpoint_line > 0 else ""
                        deny_reason = (
                            f"【GodKey 硬门禁】当前项目 `.godkey.json` 配置了必读规范清单{compact_note}，尚漏读："
                            f"{'、'.join(missing_lead_std)}。请先用 {read_verb} 逐篇读齐后再修改 `{rel_posix}`。"
                        )

            # Check C: Lead editing business source (opt-in via guard.blockLeadSourceEdits: true | "orchestrator")
            if deny_reason is None and effective_role is None:
                ble_cfg = guard_cfg.get("blockLeadSourceEdits", False)
                enforce_lead_hands_off = (ble_cfg is True) or (
                    ble_cfg == "orchestrator" and bool(pkg_ctx.orchestrator_packages)
                )
                if enforce_lead_hands_off and rel_posix:
                    rel_low = rel_posix.lower()
                    if rel_low not in pkg_ctx.lead_owned_paths:
                        pkg_note = (
                            f"（活跃编排包：{', '.join(pkg_ctx.orchestrator_packages)}）"
                            if pkg_ctx.orchestrator_packages
                            else "（.godkey.json guard.blockLeadSourceEdits=true）"
                        )
                        deny_reason = (
                            f"【GodKey 编排硬门禁】当前已启用总包禁改源码守卫{pkg_note}，总包会话禁止亲自修改业务源码 `{rel_posix}`！"
                            f"请{dispatch_hint}（确需总包统一合并的共享入口文件须在 `01-方案.md` 独立一行声明 `<!-- godkey-lead-owned: 路径 -->`）。"
                        )

            if deny_reason:
                if harness == "antigravity":
                    _emit_json({"decision": "deny", "reason": deny_reason})
                    return 0
                print(deny_reason, file=sys.stderr)
                return 2

        return _emit_allow(harness, event)

    # ------------------------------------------------------------------
    # 4. Stop hook: unified commit-mode gate (dirty working tree + active write/worker turns only)
    # ------------------------------------------------------------------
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

        # 工作区 100% 干净时直接放行，绝不回退扫描 HEAD~1..HEAD 历史提交误拦只读问答回合
        if not _working_tree_has_uncommitted_changes(project_root):
            return _emit_allow(harness, event)

        # 若轨迹可读且本窗口既未调用写工具也未派发施工 Worker（纯问答 / 只读摸底 / 阻塞发问），不打断会话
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

        reason = "【GodKey Stop 门禁拦截】检测到未通过 commit 门禁：\n" + "\n".join(f"- {f}" for f in failures)
        if harness == "antigravity":
            _emit_json({"decision": "continue", "reason": reason})
            return 0
        print(reason, file=sys.stderr)
        return 2

    return _emit_allow(harness, event)


def normalize_doc_root_arg(project_root: Path, doc_root: Optional[str]) -> Optional[str]:
    """将 --doc-root 归一化为无尾随斜杠的 POSIX 相对路径（避免 Windows 尾随反斜杠转义闭合引号崩溃）。"""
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
    """匹配 ~/、$HOME/、${HOME}/、%USERPROFILE%/ 开头并返回纯 POSIX 相对后缀（零特殊符号）。"""
    m = _HOME_PREFIX_RE.match(norm_posix)
    if not m:
        return None
    suffix = m.group(1).lstrip("/")
    return suffix if suffix else None


def _rebase_relative_override(norm_posix: str, project_root: Path, harness: str) -> str:
    """规范化项目相对 `--script-path`：Antigravity 重基到 `.agents/`，Claude Code 锚定 `${CLAUDE_PROJECT_DIR:-.}/`；绝对/主目录/环境变量或 `../` 保持原样。"""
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
    """生成不含 ~ / %USERPROFILE% / $HOME 字面量的跨平台 Python 主目录加载命令；含 shell 元字符时自动改用 bytes.fromhex 100% 免疫转义。"""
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
    """生成跨机器共享的路径表达，返回 (rendered_or_home_suffix, is_home_relative, fell_back_to_abs)。"""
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
            # Antigravity hooks 从 <project>/.agents/ 执行，相对路径必须以 .agents/ 为基准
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
    """按宿主 Shell 规则安全引用命令参数，防止 POSIX/Git Bash 误展开字面 `$` / `` ` `` / `\\`，同时保留显式环境变量前缀展开。"""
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
    """匹配非 %USERPROFILE% 的自定义 Windows 环境变量前缀 `%VAR%/suffix`，返回 (var_name, suffix)。"""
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
    """生成零 `$`/`%`/`^`/`'` 元字符的跨 OS（Windows cmd / POSIX sh 通用）Python hex 引导命令。"""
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
        # Claude Code 在 Windows 经 Git Bash (sh -c) 执行 Hook：统一正斜杠并安全引用，杜绝反斜杠被吞或 `$` 展开
        py_prefix = _quote_shell_arg(_norm_posix(py_raw), harness)
    elif os.name != "nt":
        py_prefix = py_raw if _SAFE_POSIX_UNQUOTED_RE.match(py_raw) else shlex.quote(py_raw)
    else:
        py_token = f'"{py_raw}"' if any(ch in _WIN_CMD_META_CHARS for ch in py_raw) else py_raw
        # 原生 Windows cmd /c 遇首个字符为 '"' 且含多对引号时会剥离首尾引号，加 `call ` 彻底免疫含空格/元字符解释器路径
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
    # 将 --doc-root 置于 --harness/--event 之前，确保命令末尾不以引号结尾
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
            raise ValueError(f"已有 `.agents/hooks.json` 根节点不是 JSON 对象：{target}")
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
    """按单个 handler 精准剔除旧 GodKey guard 条目，保留同组内其他自定义 Hook 与非 guard 钩子。"""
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
            raise ValueError(f"已有 `.claude/settings.json` 根节点不是 JSON 对象：{target}")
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
    """非破坏性原子校验后安装 Antigravity / Claude Code 引擎级硬守卫配置，返回 (written_paths, portable_fell_back_to_abs)。"""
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
