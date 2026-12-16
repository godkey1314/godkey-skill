#!/usr/bin/env python3
"""GodKey Skill — Cross-harness deterministic doc audit, change-package state machine, and static doc sync gate.

Depends solely on the Python 3.8+ standard library. Works on Windows, Linux, and macOS.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_ROOT = SKILL_ROOT / "assets" / "templates"

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from _gate_quality import (  # noqa: E402
    evaluate_scope_limits,
    format_quality_config_summary,
    get_hotfix_max_files,
    run_quality_gates,
    validate_quality_gates_config,
    validate_scope_limits_config,
)
from _gate_guard import (  # noqa: E402
    format_orchestration_config_summary,
    handle_guard_event,
    install_harness_hooks,
    normalize_doc_root_arg,
    validate_guard_config,
    validate_orchestration_config,
)

STATE_DIRS: Dict[str, str] = {
    "draft": "01-draft",
    "active": "02-active",
    "paused": "03-paused",
    "archive": "99-archive",
}

STATE_ALIASES: Dict[str, str] = {
    "draft": "draft",
    "01-draft": "draft",
    "active": "active",
    "02-active": "active",
    "paused": "paused",
    "03-paused": "paused",
    "shelved": "paused",
    "archive": "archive",
    "archived": "archive",
    "99-archive": "archive",
}

FULL_STATIC_ITEMS: List[str] = [
    "01-product",
    "02-user-guide",
    "03-architecture",
    "04-feature-design",
    "05-database",
    "06-standards",
    "07-deployment",
    "08-assets",
]

LITE_STATIC_ITEMS: List[str] = [
    "01-project-overview.md",
    "02-architecture-and-design.md",
    "03-standards.md",
]

DEFAULT_CODE_EXTS: Set[str] = {
    ".py", ".ipynb", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte",
    ".go", ".rs", ".java", ".kt", ".kts", ".scala", ".cs", ".cpp", ".cc",
    ".c", ".h", ".hpp", ".rb", ".php", ".swift", ".dart", ".sh", ".bash",
    ".ps1", ".sql", ".graphql", ".proto",
}

CANONICAL_RULE_KEYS: Dict[str, str] = {
    "featuredocs": "featureDocs",
    "archdocs": "archDocs",
    "dbdocs": "dbDocs",
    "opsdocs": "opsDocs",
}

LAZY_WAIVER_PHRASES: Set[str] = {
    "none", "n/a", "na", "skip", "no change", "no changes", "no need",
    "not needed", "no update", "no updates", "todo", "tbd", "unchanged",
}

LAZY_WAIVER_PATTERNS: List[re.Pattern] = [
    re.compile(
        r"^(this\s+)?(change|update|fix|task|commit)?\s*(does\s+not|doesn't|do\s+not|no|not|skip)\s+"
        r"(need|require|needs|requires)?\s*(any\s+)?(static\s+)?"
        r"(doc|docs|documentation|blueprint|snapshot|sync|update|updates)"
        r"(\s+(doc|docs|documentation|update|updates|sync|change|changes))*\.?$",
        re.IGNORECASE,
    ),
    re.compile(r"^(no|skip|none)\s+(doc|docs|update|sync|change|changes|need).*$", re.IGNORECASE),
]

NOOP_OPS_LINE_RE = re.compile(
    r"^[-*\d.\s\|]*(no|none|n/a|na|nothing|no\s+special|no\s+new|standard\s+release|standard\s+deploy|regular\s+release|not\s+applicable)",
    re.IGNORECASE,
)
OPS_REAL_SIGNAL_RE = re.compile(r"(=|`|but\s+must|however|still\s+need|\.sql\b|\.py\b|\.sh\b|\.ps1\b)", re.IGNORECASE)

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LEADING_DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[_-]+(.*)$")
FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
UNCHECKED_TASK_RE = re.compile(r"^\s*[-*+]\s+\[\s\]\s*(.*)$")
OPEN_DEFECTS_TAG_RE = re.compile(r"<!--\s*godkey-open-defects:\s*(\d+)\s*-->", re.IGNORECASE)
TEST_PLAN_HEADING_RE = re.compile(r"^#{1,2}\s*.*(?:(?<![a-z0-9])test\s+plan(?![a-z0-9])|测试计划)", re.IGNORECASE)
STATUS_COL_HEADER_RE = re.compile(r"(?:(?<![a-z0-9])(?:result|status|verdict)(?![a-z0-9])|结果|状态|结论)", re.IGNORECASE)
EXPECTED_COL_HEADER_RE = re.compile(r"(?:(?<![a-z0-9])expected(?![a-z0-9])|预期|期望)", re.IGNORECASE)
LEADING_SYMBOL_STRIP_RE = re.compile(r"^[^\w\u4e00-\u9fff]+")
TABLE_FAIL_STATUS_RE = re.compile(
    r"^(?:FAIL(?:ED)?|ERROR|BLOCK(?:ED)?|OPEN|UNRESOLVED|PENDING(?:\s*FIX)?|NOT\s*FIXED|未通过|不通过|失败|未修复|待修复|未解决|未清零|遗留待修|阻断|阻塞)(?:\b|[\s（(：:/，,。]|$)",
    re.IGNORECASE,
)
TABLE_SUMMARY_FAIL_RE = re.compile(
    r"(?:(?<![a-z0-9])[1-9]\d*\s*(?:failed|failures?|errors?)(?![a-z0-9])|[1-9]\d*\s*(?:项|个|条|例)?(?:失败|未通过|报错))",
    re.IGNORECASE,
)
VERDICT_LINE_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:\*{1,2})?(?:Overall\s+verdict|总体结论|整体结论)(?:\*{1,2})?\s*[:：]\s*(.+)$",
    re.IGNORECASE,
)
NEGATED_OPEN_PHRASE_RE = re.compile(
    r"(?:(?<![a-z0-9])(?:no|zero|0)\s+(?:block(?:ed|ing|ers?)?|fail(?:ed|ures?)?|open|unresolved|pending\s*fix(?:es)?|unfixed)(?:\s+(?:checks?|items?|issues?|defects?|blockers?|tests?))?(?![a-z0-9])|(?:无需|无|零|没有|(?<![0-9])0\s*(?:项|个|处|条)?)(?:待修复|未修复|未清零|未通过|不通过|阻断|阻塞|需返工|返工|失败|异常)(?:的)?(?:单测|测试|用例|问题|项|点|缺陷|阻塞|阻断)?)",
    re.IGNORECASE,
)
BLOCKING_VERDICT_RE = re.compile(
    r"(?:(?<![a-z0-9])(?:BLOCK(?:ED)?|FAIL(?:ED)?|REJECT(?:ED)?|PENDING\s*FIX(?:ES)?|UNRESOLVED)(?![a-z0-9])|待修复|未修复|未通过|不通过|阻断|阻塞|需返工)",
    re.IGNORECASE,
)
P01_COUNT_LINE_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:\*{1,2})?((?:(?:Open|Unresolved|Remaining)\s+)?P0\s*/\s*P1(?:\s*/\s*P2\s*/\s*P3)?\s*(?:count|summary)?|(?:(?:未清零|剩余|当前)\s*)?P0\s*/\s*P1(?:\s*/\s*P2\s*/\s*P3)?\s*(?:统计|数量|计数)?)(?:\*{1,2})?\s*[:：]\s*(.+)$",
    re.IGNORECASE,
)
P0_NUM_RE = re.compile(r"(?<![A-Za-z0-9])P0(?![A-Za-z0-9])\s*[:=：]\s*(\d+(?:\s*(?:→|->|=>)\s*\d+)*)", re.IGNORECASE)
P1_NUM_RE = re.compile(r"(?<![A-Za-z0-9])P1(?![A-Za-z0-9])\s*[:=：]\s*(\d+(?:\s*(?:→|->|=>)\s*\d+)*)", re.IGNORECASE)
P01_EXPLICIT_OPEN_LABEL_RE = re.compile(r"(?:(?<![a-z0-9])(?:open|unresolved|remaining)(?![a-z0-9])|未清零|剩余)", re.IGNORECASE)
P01_ALL_RESOLVED_RE = re.compile(
    r"(?:(?<![a-z0-9])(?:all\s+(?:fixed|resolved|cleared)|0\s+(?:open|remaining|unresolved))(?![a-z0-9])|已全部修复|全部修复|已清零|全部清零|均已修复|均已清零|剩余\s*0)",
    re.IGNORECASE,
)
P01_STILL_OPEN_RE = re.compile(
    r"(?:(?<![a-z0-9])(?:unresolved|pending(?:\s*fix(?:es)?)?|unfixed|open|[1-9]\d*\s*(?:open|remaining))(?![a-z0-9])|未修复|待修复|未清零|剩余\s*[1-9]\d*|[1-9]\d*\s*(?:项|个|处)?(?:未|待))",
    re.IGNORECASE,
)
P01_HEADING_RE = re.compile(r"^###\s*(?:P0|P1)(?![A-Za-z0-9])", re.IGNORECASE)
P01_STATUS_LABEL_RE = re.compile(
    r"(?:[*_`]{0,2})(?:re-?check(?:\s+status)?|status|复检状态|状态)(?:[*_`]{0,2})\s*[:：]",
    re.IGNORECASE,
)
P01_TRAILING_OPEN_RE = re.compile(
    r"^(?:FAIL(?:ED)?|BLOCK(?:ED)?|OPEN|UNRESOLVED|PENDING(?:\s*FIX)?|NOT\s*FIXED|待修复|未修复|未解决|未清零|遗留待修|不通过|未通过|阻断|阻塞)$",
    re.IGNORECASE,
)

DOC_WAIVER_RE = re.compile(
    r"^\s*<!--\s*doc-sync-waiver:\s*(featureDocs|archDocs|dbDocs|opsDocs)\s*\|\s*([^|]+?)\s*-->\s*$",
    re.IGNORECASE,
)
ARTIFACT_WAIVER_RE = re.compile(
    r"^\s*<!--\s*artifact-waiver:\s*(test|review)\s*\|\s*([^|]+?)\s*-->\s*$",
    re.IGNORECASE,
)
BASE_COMMIT_RE = re.compile(r"<!--\s*godkey-base-commit:\s*([0-9a-fA-F]{7,40})\s*-->")
PACKAGE_TYPE_RE = re.compile(r"<!--\s*godkey-package-type:\s*(feature|review)\s*-->", re.IGNORECASE)


@dataclass
class ChangedEntry:
    status: str  # A, M, D, R, C, ?
    path: str
    old_path: Optional[str] = None


class GateConfigError(Exception):
    pass


def today_str() -> str:
    return dt.date.today().isoformat()


def now_str() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def to_posix_rel(path: Path, root: Path) -> Optional[str]:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def is_path_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def run_git(project_root: Path, args: Sequence[str]) -> Tuple[int, str, str]:
    cmd = ["git", "-C", str(project_root), "-c", "core.quotepath=false", *args]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", "git command not found"


def is_git_repo(project_root: Path) -> bool:
    code, out, _ = run_git(project_root, ["rev-parse", "--is-inside-work-tree"])
    return code == 0 and out.strip().lower() == "true"


def get_head_commit(project_root: Path) -> str:
    if not is_git_repo(project_root):
        return ""
    code, out, _ = run_git(project_root, ["rev-parse", "--short=12", "HEAD"])
    return out.strip() if code == 0 else ""


def commit_exists(project_root: Path, ref: str) -> bool:
    if not ref or not is_git_repo(project_root):
        return False
    code, _, _ = run_git(project_root, ["cat-file", "-e", f"{ref}^{{commit}}"])
    return code == 0


def is_git_ignored(project_root: Path, rel_posix: str) -> bool:
    if not rel_posix or not is_git_repo(project_root):
        return False
    code, _, _ = run_git(project_root, ["check-ignore", "-q", "--", rel_posix])
    return code == 0


def is_git_tracked(project_root: Path, rel_posix: str) -> bool:
    if not rel_posix or not is_git_repo(project_root):
        return False
    code, _, _ = run_git(project_root, ["ls-files", "--error-unmatch", "--", rel_posix])
    return code == 0


def is_hotfix_local_only(project_root: Path, hotfix_rel: str) -> bool:
    return is_git_ignored(project_root, hotfix_rel) and not is_git_tracked(project_root, hotfix_rel)


def is_active_progress_local_only(
    project_root: Path, changes_rel: str, package_dir: Optional[Path] = None
) -> bool:
    if package_dir is not None:
        prog_rel = to_posix_rel(package_dir / "02-progress.md", project_root)
        if prog_rel:
            return is_git_ignored(project_root, prog_rel) and not is_git_tracked(project_root, prog_rel)
    probe_rel = f"{changes_rel}/{STATE_DIRS['active']}/_probe/02-progress.md"
    return is_git_ignored(project_root, probe_rel)


HOTFIX_ENTRY_HEADER_RE = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s*[—\-–]\s*(.+)$")


def parse_hotfix_entries(hotfix_path: Path) -> List[Tuple[str, str]]:
    """Parse hotfix-log.md entries into [(date_str, block_text), ...]."""
    if not hotfix_path.is_file():
        return []
    entries: List[Tuple[str, str]] = []
    cur_date: Optional[str] = None
    cur_lines: List[str] = []
    for raw in hotfix_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = HOTFIX_ENTRY_HEADER_RE.match(raw.strip())
        if m:
            if cur_date is not None:
                entries.append((cur_date, "\n".join(cur_lines)))
            cur_date = m.group(1)
            cur_lines = [raw]
        elif cur_date is not None:
            cur_lines.append(raw)
    if cur_date is not None:
        entries.append((cur_date, "\n".join(cur_lines)))
    return entries


def _hotfix_body_mentions_file(body: str, rel_posix: str) -> bool:
    norm_body = body.replace("\\", "/").lower()
    norm_rel = rel_posix.replace("\\", "/").strip("./").lower()
    if norm_rel and norm_rel in norm_body:
        return True
    fname = Path(norm_rel).name
    if not fname:
        return False
    return bool(re.search(rf"(?<![a-z0-9_.\-/]){re.escape(fname)}(?![a-z0-9_.\-])", norm_body))


def has_local_hotfix_for_files(
    hotfix_path: Path,
    code_files: Sequence[str],
    check_recent_date: bool = True,
) -> Tuple[bool, str]:
    """Verify the latest substantive hotfix-log.md entry on disk when gitignored and untracked."""
    entries = parse_hotfix_entries(hotfix_path)
    if not entries:
        return False, f"Local `{hotfix_path.name}` has no valid hotfix entries"

    entry_date, body = entries[-1]
    body_lines = strip_template_noise(body)
    if len(body_lines) < 2:
        return False, f"Latest entry ({entry_date}) in local `{hotfix_path.name}` lacks substantive details"

    if check_recent_date:
        try:
            d = dt.date.fromisoformat(entry_date)
        except ValueError:
            return False, f"Latest entry in local `{hotfix_path.name}` has invalid date ({entry_date})"
        today = dt.date.today()
        if abs((today - d).days) > 1:
            return False, f"Latest entry in local `{hotfix_path.name}` is dated {entry_date} (not today); append a record for this fix"

    missing = [cf for cf in code_files if not _hotfix_body_mentions_file(body, cf)]
    if missing:
        return False, f"Latest entry ({entry_date}) in local `{hotfix_path.name}` does not mention modified file(s): {', '.join(missing)}"

    return True, f"latest entry {entry_date} covers {', '.join(code_files)}"


def find_local_active_progress(
    project_root: Path, changes_root: Path, package_dir: Optional[Path] = None
) -> List[str]:
    """Inspect untracked local active packages for substantive 02-progress.md content when gitignored."""
    tpl_prog = TEMPLATES_ROOT / "change-package" / "02-progress.md"
    candidates: List[Path]
    if package_dir is not None:
        candidates = [package_dir]
    else:
        candidates = list_state_packages(changes_root).get("active", [])

    matched: List[str] = []
    for pkg in candidates:
        prog = pkg / "02-progress.md"
        if not prog.is_file():
            continue
        prog_rel = to_posix_rel(prog, project_root)
        if prog_rel and is_git_tracked(project_root, prog_rel):
            continue
        added = meaningful_added_lines(prog, tpl_prog)
        added_chars = sum(len(re.sub(r"\s+", "", ln)) for ln in added)
        if added and added_chars >= 18:
            mtime = dt.datetime.fromtimestamp(prog.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            matched.append(f"{pkg.name} (updated {mtime})")
    return matched


def default_config_for(profile: str) -> Dict:
    tpl_cfg = TEMPLATES_ROOT / profile / ".godkey.json"
    return json.loads(tpl_cfg.read_text(encoding="utf-8"))


def load_config(doc_root: Path) -> Optional[Dict]:
    cfg_path = doc_root / ".godkey.json"
    if not cfg_path.is_file():
        return None
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GateConfigError(f"Invalid JSON in config file: {cfg_path} ({exc})") from exc
    if not isinstance(raw, dict):
        raise GateConfigError(f"Config root must be a JSON object: {cfg_path}")

    profile = raw.get("profile", "full")
    if profile not in ("full", "lite"):
        raise GateConfigError(f"Invalid profile in {cfg_path} (expected 'full' or 'lite')")

    merged = default_config_for(profile)
    for k, v in raw.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = {**merged[k], **v}
        else:
            merged[k] = v
    merged["qualityGates"] = validate_quality_gates_config(
        merged.get("qualityGates"), cfg_path, GateConfigError
    )
    merged["scopeLimits"] = validate_scope_limits_config(
        merged.get("scopeLimits"), cfg_path, GateConfigError
    )
    merged["orchestration"] = validate_orchestration_config(
        merged.get("orchestration"), cfg_path, GateConfigError
    )
    merged["guard"] = validate_guard_config(
        merged.get("guard"), cfg_path, GateConfigError
    )
    return merged


def has_source_files_within_depth(project_root: Path, max_depth: int = 2) -> bool:
    build_markers = {
        "package.json", "pyproject.toml", "requirements.txt", "go.mod",
        "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts",
        "Makefile", "CMakeLists.txt", "AGENTS.md", "CLAUDE.md",
    }
    for marker in build_markers:
        if (project_root / marker).is_file():
            return True

    skip_dirs = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}

    def _walk(cur: Path, depth: int) -> bool:
        try:
            entries = list(cur.iterdir())
        except OSError:
            return False
        for entry in entries:
            if entry.name.startswith(".") or entry.name in skip_dirs:
                continue
            if entry.is_file() and entry.suffix.lower() in DEFAULT_CODE_EXTS:
                return True
            if entry.is_dir() and depth < max_depth:
                if _walk(entry, depth + 1):
                    return True
        return False

    return _walk(project_root, 0)


def find_all_doc_candidates(project_root: Path) -> List[Tuple[str, Path, Dict]]:
    direct_dirs = [p for p in sorted(project_root.iterdir()) if p.is_dir() and not p.name.startswith(".")]
    preferred = [p for p in direct_dirs if p.name in ("doc", "docs") or p.name.endswith("_doc")]
    others = [p for p in direct_dirs if p not in preferred]

    found: List[Tuple[str, Path, Dict]] = []
    seen: Set[Path] = set()

    for cand in preferred + others:
        cfg = load_config(cand)
        if cfg:
            found.append((cfg["profile"], cand, cfg))
            seen.add(cand)

    for cand in preferred:
        if cand in seen:
            continue
        if (cand / "09-changes").is_dir():
            found.append(("full", cand, default_config_for("full")))
            seen.add(cand)
        elif (cand / "04-changes").is_dir():
            found.append(("lite", cand, default_config_for("lite")))
            seen.add(cand)

    return found


def discover_project_doc(
    project_root: Path, explicit_doc_root: Optional[str] = None
) -> Tuple[str, Optional[Path], Optional[Dict], List[Path]]:
    """Return (mode, doc_root, config, extra_candidates).
    mode values: full | lite | external | uninitialized
    """
    if explicit_doc_root:
        cand = Path(explicit_doc_root)
        if not cand.is_absolute():
            cand = (project_root / cand).resolve()
        if not is_path_within(cand, project_root):
            raise GateConfigError(f"--doc-root must stay inside project root: {cand} (root: {project_root})")
        if cand.is_dir():
            cfg = load_config(cand)
            if cfg:
                return cfg["profile"], cand, cfg, []
            if (cand / "09-changes").is_dir():
                return "full", cand, default_config_for("full"), []
            if (cand / "04-changes").is_dir():
                return "lite", cand, default_config_for("lite"), []
        return "uninitialized", cand, None, []

    candidates = find_all_doc_candidates(project_root)
    if candidates:
        mode, chosen, cfg = candidates[0]
        extras = [c[1] for c in candidates[1:]]
        return mode, chosen, cfg, extras

    if has_source_files_within_depth(project_root, max_depth=2):
        return "external", None, None, []

    for readme_name in ("README.md", "README.rst"):
        rp = project_root / readme_name
        if rp.is_file():
            non_empty = [ln for ln in rp.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
            if len(non_empty) > 15:
                return "external", None, None, []
    docs_dir = project_root / "docs"
    if docs_dir.is_dir() and any(f.is_file() for f in docs_dir.rglob("*")):
        return "external", None, None, []

    return "uninitialized", None, None, []


def strip_template_noise(text: str) -> List[str]:
    lines: List[str] = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("#") or s.startswith(">") or s.startswith("---") or s.startswith("```"):
            continue
        if s.startswith("--"):
            continue
        if s.startswith("<!--") and s.endswith("-->"):
            continue
        if re.fullmatch(r"[\|\-\:\s]+", s):
            continue
        if "[TODO" in s or "[Leave blank if none]" in s or "[Original behavior]" in s or "[New behavior]" in s:
            continue
        lines.append(s)
    return lines


def template_line_set(template_path: Path) -> Set[str]:
    if not template_path.is_file():
        return set()
    raw = template_path.read_text(encoding="utf-8")
    cleaned = re.sub(r"\{\{[A-Z0-9_]+\}\}", "", raw)
    return set(strip_template_noise(cleaned))


def meaningful_added_lines(actual_path: Path, template_path: Optional[Path] = None) -> List[str]:
    if not actual_path.is_file():
        return []
    actual_lines = strip_template_noise(actual_path.read_text(encoding="utf-8", errors="replace"))
    if template_path and template_path.is_file():
        tpl_lines = template_line_set(template_path)
        result = []
        for line in actual_lines:
            if (
                line.startswith("- Initialized change package `")
                or line.startswith("- State transition:")
                or line.startswith("- Passed `godkey_gate.py")
            ):
                continue
            if line in tpl_lines:
                continue
            result.append(line)
        return result
    return actual_lines


def inspect_static_item(path: Path, template_equiv: Optional[Path] = None, is_default_spec: bool = False) -> str:
    if not path.exists():
        return "MISSING"

    if path.is_file():
        added = meaningful_added_lines(path, template_equiv)
        if not added:
            return "DEFAULT_STANDARDS (uncustomized)" if is_default_spec else "TEMPLATE_ONLY"
        return "READY"

    files = [f for f in path.rglob("*") if f.is_file() and f.name != ".gitkeep"]
    if not files:
        return "EMPTY_DIR"

    non_template_files = [f for f in files if not f.name.startswith("_")]
    if not non_template_files:
        return "TEMPLATE_ONLY"

    customized = 0
    for f in non_template_files:
        rel = f.relative_to(path)
        tpl_f = (template_equiv / rel) if (template_equiv and template_equiv.is_dir()) else None
        if tpl_f is None or not tpl_f.is_file():
            if f.suffix.lower() in {".md", ".txt", ".sql"}:
                if strip_template_noise(f.read_text(encoding="utf-8", errors="replace")):
                    customized += 1
            else:
                customized += 1
        else:
            if meaningful_added_lines(f, tpl_f):
                customized += 1

    if customized > 0:
        return "READY"
    return "DEFAULT_STANDARDS (uncustomized)" if is_default_spec else "TEMPLATE_ONLY"


def list_state_packages(changes_root: Path) -> Dict[str, List[Path]]:
    result: Dict[str, List[Path]] = {}
    for key, dirname in STATE_DIRS.items():
        sdir = changes_root / dirname
        if not sdir.is_dir():
            result[key] = []
            continue
        pkgs = sorted(
            [p for p in sdir.iterdir() if p.is_dir() and not p.name.startswith(".")],
            key=lambda p: p.name,
        )
        result[key] = pkgs
    return result


def find_package(
    changes_root: Path, query: str, allowed_states: Sequence[str] = ("draft", "active", "paused")
) -> Tuple[Optional[str], Optional[Path], List[Tuple[str, Path]]]:
    matches: List[Tuple[str, Path]] = []
    pkgs_by_state = list_state_packages(changes_root)
    for st in allowed_states:
        for p in pkgs_by_state.get(st, []):
            if p.name == query:
                return st, p, [(st, p)]
            if query in p.name:
                matches.append((st, p))
    if len(matches) == 1:
        return matches[0][0], matches[0][1], matches
    return None, None, matches


def sanitize_name(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "-", name.strip()).strip("-")
    if not cleaned or cleaned in (".", ".."):
        raise ValueError("Package name cannot be empty or a dot path segment")
    return cleaned


def strip_leading_date_prefix(name: str) -> str:
    """Strip redundant leading YYYY-MM-DD_ / YYYY-MM-DD- date prefix(es) to prevent duplicate YYYY-MM-DD_YYYY-MM-DD_ names."""
    cur = name.strip()
    while True:
        m = LEADING_DATE_PREFIX_RE.match(cur)
        if not m:
            break
        date_candidate, rest = m.group(1), m.group(2).strip()
        if not rest:
            break
        try:
            dt.date.fromisoformat(date_candidate)
        except ValueError:
            break
        cur = rest
    return cur


def validate_date_str(date_str: str) -> str:
    if not DATE_RE.fullmatch(date_str):
        raise ValueError(f"--date must match YYYY-MM-DD, got: {date_str}")
    try:
        dt.date.fromisoformat(date_str)
    except ValueError as exc:
        raise ValueError(f"--date is not a valid calendar date: {date_str}") from exc
    return date_str


def is_valid_waiver_reason(reason: str) -> bool:
    s = reason.strip().strip(".!;,")
    if len(s) < 12:
        return False
    low = s.lower()
    if low in LAZY_WAIVER_PHRASES:
        return False
    if low in ("concrete reason", "concrete reason (min 12 chars)"):
        return False
    distinct_chars = {ch for ch in low if not ch.isspace()}
    if len(distinct_chars) < 6:
        return False
    for pat in LAZY_WAIVER_PATTERNS:
        if pat.match(s):
            return False
    return True


def parse_doc_waivers_from_lines(lines: Sequence[str]) -> Tuple[Dict[str, str], List[str]]:
    valid: Dict[str, str] = {}
    invalid: List[str] = []
    for raw_line in lines:
        m = DOC_WAIVER_RE.match(raw_line)
        if not m:
            continue
        raw_key = m.group(1).lower()
        key = CANONICAL_RULE_KEYS.get(raw_key, m.group(1))
        reason = m.group(2).strip()
        if reason.lower() in ("concrete reason", "concrete reason (min 12 chars)"):
            continue
        if is_valid_waiver_reason(reason):
            valid[key] = reason
        else:
            invalid.append(
                f"{key}: '{reason}' (waiver reason too vague/short; provide at least 12 chars of concrete rationale)"
            )
    return valid, invalid


def parse_doc_waivers_from_files(paths: Sequence[Path]) -> Tuple[Dict[str, str], List[str]]:
    lines: List[str] = []
    for p in paths:
        if p.is_file():
            lines.extend(p.read_text(encoding="utf-8", errors="replace").splitlines())
    return parse_doc_waivers_from_lines(lines)


def parse_doc_waivers_from_diff(
    project_root: Path,
    target_rel_paths: Sequence[str],
    diff_source: str = "working-tree",
    staged: bool = False,
    base_ref: Optional[str] = None,
) -> Tuple[Dict[str, str], List[str]]:
    """Without --package, inspect only newly added waiver lines in this diff to prevent permanent poison waivers."""
    if not target_rel_paths or not is_git_repo(project_root):
        return {}, []
    added_lines: List[str] = []
    if diff_source == "root..HEAD":
        for rel in target_rel_paths:
            fp = project_root / rel
            if fp.is_file():
                added_lines.extend(fp.read_text(encoding="utf-8", errors="replace").splitlines())
        return parse_doc_waivers_from_lines(added_lines)

    if diff_source == "HEAD~1..HEAD":
        _, out, _ = run_git(project_root, ["diff", "-U0", "HEAD~1", "HEAD", "--", *target_rel_paths])
    elif staged:
        _, out, _ = run_git(project_root, ["diff", "--cached", "-U0", "--", *target_rel_paths])
    elif base_ref and commit_exists(project_root, base_ref):
        _, out, _ = run_git(project_root, ["diff", "-U0", base_ref, "--", *target_rel_paths])
    else:
        _, out1, _ = run_git(project_root, ["diff", "-U0", "--", *target_rel_paths])
        _, out2, _ = run_git(project_root, ["diff", "--cached", "-U0", "--", *target_rel_paths])
        out = out1 + "\n" + out2

    for line in out.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added_lines.append(line[1:])

    if diff_source not in ("HEAD~1..HEAD", "staged (--cached)"):
        _, untracked, _ = run_git(project_root, ["ls-files", "--others", "--exclude-standard", "--", *target_rel_paths])
        for u in untracked.splitlines():
            up = project_root / u.strip()
            if up.is_file():
                added_lines.extend(up.read_text(encoding="utf-8", errors="replace").splitlines())

    return parse_doc_waivers_from_lines(added_lines)


def parse_artifact_waiver(path: Path, kind: str) -> Optional[str]:
    if not path.is_file():
        return None
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = ARTIFACT_WAIVER_RE.match(raw_line)
        if not m:
            continue
        if m.group(1).lower() == kind.lower():
            reason = m.group(2).strip()
            if reason.lower() in ("concrete reason", "concrete reason (min 12 chars)"):
                continue
            if is_valid_waiver_reason(reason):
                return reason
    return None


def read_base_commit(pkg_dir: Path) -> str:
    prog = pkg_dir / "02-progress.md"
    if not prog.is_file():
        return ""
    m = BASE_COMMIT_RE.search(prog.read_text(encoding="utf-8", errors="replace"))
    return m.group(1) if m else ""


def read_package_type(pkg_dir: Path) -> str:
    review_doc = pkg_dir / "04-review.md"
    has_review_marker = False
    if review_doc.is_file():
        m = PACKAGE_TYPE_RE.search(review_doc.read_text(encoding="utf-8", errors="replace"))
        if m and m.group(1).lower() == "review":
            has_review_marker = True
    if not has_review_marker:
        return "feature"

    feature_only_items = [
        name for name in ("01-plan.md", "02-progress.md", "03-test.md", "ops")
        if (pkg_dir / name).exists()
    ]
    if feature_only_items:
        raise GateConfigError(
            f"Feature package `{pkg_dir.name}` contains feature artifacts ({', '.join(feature_only_items)}) "
            "and a forged `godkey-package-type: review` marker; bypassing the archive gate is forbidden."
        )
    return "review"


def is_test_path(rel_posix: str) -> bool:
    parts = [p.lower() for p in Path(rel_posix).parts]
    fname = parts[-1] if parts else ""
    if any(p in {"test", "tests", "__tests__", "spec", "specs", "evals"} for p in parts[:-1]):
        return True
    if fname.startswith("test_") or "_test." in fname or ".test." in fname or ".spec." in fname:
        return True
    return False


def matches_hints(rel_posix: str, hints: Sequence[str]) -> bool:
    low = rel_posix.lower()
    parts = [p.lower() for p in Path(rel_posix).parts]
    fname = parts[-1] if parts else ""
    for h in hints:
        hl = h.lower().strip()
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


def module_dir_of(rel_posix: str) -> str:
    parent_parts = Path(rel_posix).parent.parts
    if not parent_parts or parent_parts == (".",):
        return ""
    if len(parent_parts) >= 2:
        return "/".join(parent_parts[:2])
    return parent_parts[0]


def parse_name_status(raw: str) -> List[ChangedEntry]:
    entries: List[ChangedEntry] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code = parts[0].strip()
        if code.startswith(("R", "C")) and len(parts) >= 3:
            entries.append(ChangedEntry(status=code[0], path=parts[2].strip(), old_path=parts[1].strip()))
        else:
            entries.append(ChangedEntry(status=code[0], path=parts[1].strip()))
    return entries


def merge_entries(all_entries: Sequence[ChangedEntry]) -> List[ChangedEntry]:
    by_path: Dict[str, ChangedEntry] = {}
    for e in all_entries:
        if e.path not in by_path or e.status in ("R", "C", "A"):
            by_path[e.path] = e
    return sorted(by_path.values(), key=lambda x: x.path)


def matching_static_template(mode: str, doc_root_rel: str, rel_posix: str) -> Optional[Path]:
    prefix = f"{doc_root_rel}/" if doc_root_rel and doc_root_rel != "." else ""
    sub = rel_posix[len(prefix):] if prefix and rel_posix.startswith(prefix) else rel_posix
    direct = TEMPLATES_ROOT / mode / sub
    if direct.is_file():
        return direct
    if mode == "full" and sub.startswith("04-feature-design/") and sub.endswith(".md"):
        mod_tpl = TEMPLATES_ROOT / "full" / "04-feature-design" / "_module-design-template.md"
        if mod_tpl.is_file():
            return mod_tpl
    return None


def has_non_whitespace_change(
    project_root: Path,
    rel_posix: str,
    status: str,
    diff_source: str = "working-tree",
    mode: str = "full",
    doc_root_rel: str = "doc",
    staged: bool = False,
    base_ref: Optional[str] = None,
) -> bool:
    if status == "D":
        return False

    if status in ("A", "?", "R", "C") or diff_source == "root..HEAD":
        p = project_root / rel_posix
        if not p.is_file():
            return True
        tpl = matching_static_template(mode, doc_root_rel, rel_posix)
        if tpl is not None:
            return bool(meaningful_added_lines(p, tpl))
        return bool(strip_template_noise(p.read_text(encoding="utf-8", errors="replace")))

    if diff_source == "HEAD~1..HEAD":
        _, out, _ = run_git(project_root, ["diff", "-w", "--ignore-blank-lines", "HEAD~1", "HEAD", "--", rel_posix])
    elif staged:
        _, out, _ = run_git(project_root, ["diff", "--cached", "-w", "--ignore-blank-lines", "--", rel_posix])
    elif base_ref and commit_exists(project_root, base_ref):
        _, out, _ = run_git(project_root, ["diff", "-w", "--ignore-blank-lines", base_ref, "--", rel_posix])
    else:
        _, o1, _ = run_git(project_root, ["diff", "-w", "--ignore-blank-lines", "--", rel_posix])
        _, o2, _ = run_git(project_root, ["diff", "--cached", "-w", "--ignore-blank-lines", "--", rel_posix])
        out = o1 + o2

    for line in out.splitlines():
        if line.startswith(("+", "-")) and not line.startswith(("+++", "---")):
            if line[1:].strip():
                return True
    return False


def collect_changed_files(
    project_root: Path,
    staged: bool = False,
    base_ref: Optional[str] = None,
) -> Tuple[str, List[ChangedEntry], Optional[str], bool]:
    if not is_git_repo(project_root):
        return "non-git", [], None, False

    if staged:
        _, out, _ = run_git(project_root, ["diff", "--cached", "--name-status"])
        baseline = "HEAD" if commit_exists(project_root, "HEAD") else None
        return "staged (--cached)", merge_entries(parse_name_status(out)), baseline, False

    if base_ref and commit_exists(project_root, base_ref):
        _, out, _ = run_git(project_root, ["diff", "--name-status", base_ref])
        entries = parse_name_status(out)
        _, untracked, _ = run_git(project_root, ["ls-files", "--others", "--exclude-standard"])
        for u in untracked.splitlines():
            u = u.strip()
            if u:
                entries.append(ChangedEntry(status="?", path=u))
        return f"base {base_ref}..working-tree", merge_entries(entries), base_ref, False

    entries: List[ChangedEntry] = []
    for diff_args in (["diff", "--name-status"], ["diff", "--cached", "--name-status"]):
        _, out, _ = run_git(project_root, diff_args)
        entries.extend(parse_name_status(out))
    _, untracked, _ = run_git(project_root, ["ls-files", "--others", "--exclude-standard"])
    for u in untracked.splitlines():
        u = u.strip()
        if u:
            entries.append(ChangedEntry(status="?", path=u))

    if entries:
        baseline = "HEAD" if commit_exists(project_root, "HEAD") else None
        return "working-tree", merge_entries(entries), baseline, False

    if commit_exists(project_root, "HEAD~1"):
        _, out, _ = run_git(project_root, ["diff", "--name-status", "HEAD~1", "HEAD"])
        return "HEAD~1..HEAD", merge_entries(parse_name_status(out)), "HEAD~1", False
    if commit_exists(project_root, "HEAD"):
        _, out, _ = run_git(project_root, ["diff-tree", "--no-commit-id", "--name-status", "-r", "--root", "HEAD"])
        return "root..HEAD", merge_entries(parse_name_status(out)), None, True

    return "working-tree (clean)", [], None, False


def doc_rule_satisfied(static_changed: Sequence[str], doc_root_rel: str, targets: Sequence[str]) -> bool:
    prefix = f"{doc_root_rel}/" if doc_root_rel and doc_root_rel != "." else ""
    for rel in static_changed:
        sub = rel[len(prefix):] if prefix and rel.startswith(prefix) else rel
        for t in targets:
            t_norm = t.strip("/")
            if sub == t_norm or sub.startswith(f"{t_norm}/"):
                return True
    return False


def _iter_non_code_lines(text: str) -> List[Tuple[int, str]]:
    """Iterate Markdown lines outside fenced code blocks (``` / ~~~), returning [(1-based lineno, line), ...]."""
    result: List[Tuple[int, str]] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for lineno, raw in enumerate(text.splitlines(), start=1):
        m_fence = FENCE_OPEN_RE.match(raw)
        if not in_fence:
            if m_fence:
                marker = m_fence.group(1)
                if marker[0] == "`" and "`" in m_fence.group(2):
                    result.append((lineno, raw))
                else:
                    in_fence = True
                    fence_char = marker[0]
                    fence_len = len(marker)
            else:
                result.append((lineno, raw))
        else:
            if m_fence and m_fence.group(1)[0] == fence_char and len(m_fence.group(1)) >= fence_len and not m_fence.group(2).strip():
                in_fence = False
    return result


def _split_md_table_row(line: str) -> List[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith(r"\|"):
        stripped = stripped[:-1]
    return [cell.replace(r"\|", "|").strip() for cell in re.split(r"(?<!\\)\|", stripped)]


def _is_md_table_sep(cells: Sequence[str]) -> bool:
    non_empty = [c.replace(" ", "") for c in cells if c.strip()]
    return bool(non_empty) and all(re.fullmatch(r":?-{2,}:?", c) for c in non_empty)


def _normalize_status_cell(raw_val: str) -> str:
    final = re.split(r"(?:→|->|=>)", raw_val)[-1].strip()
    cleaned = final.strip("*`_~[]()（）。. ")
    return LEADING_SYMBOL_STRIP_RE.sub("", cleaned).strip()


def _is_failing_status_text(raw_val: str) -> bool:
    stripped = raw_val.strip()
    if not stripped or stripped.startswith(("[TODO", "[待填写", "—", "-")):
        return False
    clean = _normalize_status_cell(stripped)
    if not clean:
        return False
    return bool(TABLE_FAIL_STATUS_RE.match(clean) or TABLE_SUMMARY_FAIL_RE.search(clean))


def _check_review_verdict_line(fpath: Path, lineno: int, raw: str) -> Optional[str]:
    m_verdict = VERDICT_LINE_RE.match(raw)
    if not m_verdict:
        return None
    val = m_verdict.group(1).strip()
    if val.startswith(("[TODO", "[待填写")):
        return None
    final_stage = re.split(r"(?:→|->|=>)", val)[-1].strip()
    scrubbed = NEGATED_OPEN_PHRASE_RE.sub(" ", final_stage.strip("*`_~[]()（） "))
    if BLOCKING_VERDICT_RE.search(scrubbed):
        return f"{fpath.name}:{lineno} overall review verdict is still blocking/unresolved (`{final_stage[:60]}`); refusing to archive"
    return None


def _extract_final_count(pattern: re.Pattern, text: str) -> int:
    m = pattern.search(text)
    if not m:
        return 0
    return int(re.split(r"(?:→|->|=>)", m.group(1))[-1].strip())


def _check_review_p01_count_line(fpath: Path, lineno: int, raw: str) -> Optional[str]:
    m_cnt = P01_COUNT_LINE_RE.match(raw)
    if not m_cnt:
        return None
    label_part, val_part = m_cnt.group(1), m_cnt.group(2).strip()
    p0_n = _extract_final_count(P0_NUM_RE, val_part)
    p1_n = _extract_final_count(P1_NUM_RE, val_part)
    if p0_n <= 0 and p1_n <= 0:
        return None
    explicit_open_label = bool(P01_EXPLICIT_OPEN_LABEL_RE.search(label_part))
    scrubbed_val = NEGATED_OPEN_PHRASE_RE.sub(" ", val_part)
    clearly_closed = (
        not explicit_open_label
        and bool(P01_ALL_RESOLVED_RE.search(val_part))
        and not bool(P01_STILL_OPEN_RE.search(scrubbed_val))
    )
    if not clearly_closed:
        return f"{fpath.name}:{lineno} still reports unresolved blockers (P0={p0_n}, P1={p1_n}); resolve and re-verify before archiving"
    return None


def _check_review_p01_item(
    fpath: Path,
    lineno: int,
    s: str,
    *,
    in_table_body: bool,
    table_cells: Optional[List[str]],
    status_col_indices: Sequence[int],
) -> Optional[str]:
    if "[None /" in s or "[无 /" in s or "[TODO" in s or "[待填写" in s:
        return None
    if table_cells is not None:
        if not in_table_body:
            return None
        cols = list(status_col_indices) if status_col_indices else ([len(table_cells) - 1] if table_cells else [])
        for idx in cols:
            if idx < len(table_cells) and _is_failing_status_text(table_cells[idx]):
                return f"{fpath.name}:{lineno} P0/P1 table row has unclosed status `{table_cells[idx].strip()}`; refusing to archive"
        return None
    if not (s.startswith(("-", "*", "+")) or re.match(r"^\d+[.)]\s+", s)):
        return None

    label_matches = list(P01_STATUS_LABEL_RE.finditer(s))
    if label_matches:
        status_segment = re.split(r"[|｜]", s[label_matches[-1].end() :], maxsplit=1)[0].strip()
        if _is_failing_status_text(status_segment):
            return f"{fpath.name}:{lineno} P0/P1 list item is still marked open/unfixed (`{status_segment[:40]}`); refusing to archive"
        return None

    tail = re.split(r"(?:→|->|=>)", s)[-1].strip()
    parts = re.split(r"[|｜—:]|：|--", tail)
    if len(parts) > 1:
        last_tok = _normalize_status_cell(parts[-1])
        if last_tok and P01_TRAILING_OPEN_RE.match(last_tok):
            return f"{fpath.name}:{lineno} P0/P1 list item ends with unclosed status `{last_tok}`; refusing to archive"
    m_paren = re.search(r"[（(\[]([^（）()\[\]]+)[）)\]]\s*[。.!！]*$", tail)
    if m_paren:
        badge = _normalize_status_cell(m_paren.group(1))
        if badge and P01_TRAILING_OPEN_RE.match(badge):
            return f"{fpath.name}:{lineno} P0/P1 list item has unclosed status badge `{badge}`; refusing to archive"
    return None


def check_archive_artifact_closure(fpath: Path, artifact_kind: str) -> List[str]:
    """Enforce closure hygiene on test/review reports before archive: block unchecked items, failing table rows, and open P0/P1 blockers."""
    if not fpath.is_file():
        return []
    text = fpath.read_text(encoding="utf-8", errors="replace")
    errors: List[str] = []
    non_code = _iter_non_code_lines(text)

    prev_table_cells: Optional[List[str]] = None
    status_col_indices: List[int] = []
    in_table_body = False
    in_test_plan_section = False
    in_p01_section = False

    for lineno, raw in non_code:
        s = raw.strip()

        m_open = OPEN_DEFECTS_TAG_RE.search(raw)
        if m_open and int(m_open.group(1)) > 0:
            errors.append(
                f"{fpath.name}:{lineno} declares {m_open.group(1)} unresolved defect(s) (`godkey-open-defects`); refusing to archive"
            )

        m_task = UNCHECKED_TASK_RE.match(raw)
        if m_task:
            label = m_task.group(1).strip()
            snippet = (label[:56] + "...") if len(label) > 56 else label
            errors.append(f"{fpath.name}:{lineno} has an unchecked checklist item: `{snippet}`")

        m_hdr = re.match(r"^(#{1,6})\s*(.*)$", s)
        if m_hdr:
            lvl = len(m_hdr.group(1))
            if artifact_kind == "test" and lvl <= 2:
                in_test_plan_section = bool(TEST_PLAN_HEADING_RE.match(s))
            if artifact_kind == "review" and lvl <= 3:
                in_p01_section = (lvl == 3) and bool(P01_HEADING_RE.match(s))

        table_cells: Optional[List[str]] = None
        if s.startswith("|") and s.count("|") >= 2:
            table_cells = _split_md_table_row(s)
            if not in_table_body:
                if prev_table_cells is not None and _is_md_table_sep(table_cells):
                    in_table_body = True
                    status_col_indices = [
                        idx
                        for idx, hdr in enumerate(prev_table_cells)
                        if STATUS_COL_HEADER_RE.search(hdr) and not EXPECTED_COL_HEADER_RE.search(hdr)
                    ]
                    continue
                prev_table_cells = table_cells
            elif artifact_kind == "test" and not in_test_plan_section and status_col_indices:
                for col_idx in status_col_indices:
                    if col_idx < len(table_cells) and _is_failing_status_text(table_cells[col_idx]):
                        errors.append(
                            f"{fpath.name}:{lineno} verification table contains failing/unresolved status `{table_cells[col_idx].strip()}`; refusing to archive"
                        )
        else:
            prev_table_cells = None
            status_col_indices = []
            in_table_body = False

        if artifact_kind != "review":
            continue

        verdict_err = _check_review_verdict_line(fpath, lineno, raw)
        if verdict_err:
            errors.append(verdict_err)

        cnt_err = _check_review_p01_count_line(fpath, lineno, raw)
        if cnt_err:
            errors.append(cnt_err)

        if in_p01_section:
            item_err = _check_review_p01_item(
                fpath,
                lineno,
                s,
                in_table_body=in_table_body,
                table_cells=table_cells,
                status_col_indices=status_col_indices,
            )
            if item_err:
                errors.append(item_err)

    return errors


def has_substantive_artifact(actual_path: Path, template_path: Path) -> Tuple[bool, str]:
    if not actual_path.is_file():
        return False, f"Missing required file: {actual_path.name}"
    text = actual_path.read_text(encoding="utf-8", errors="replace")
    remaining_todos = text.count("[TODO")
    added = meaningful_added_lines(actual_path, template_path)
    added_chars = sum(len(re.sub(r"\s+", "", ln)) for ln in added)
    if len(added) < 2 or added_chars < 30:
        return False, f"{actual_path.name} lacks substantive content ({len(added)} lines / {added_chars} non-space chars added)"
    if remaining_todos >= 4:
        return False, f"{actual_path.name} still contains {remaining_todos} unfilled `[TODO` placeholders"
    return True, ""


def deploy_notes_has_real_changes(deploy_notes_path: Path) -> bool:
    tpl_deploy = TEMPLATES_ROOT / "change-package" / "ops" / "deploy-notes.md"
    added = meaningful_added_lines(deploy_notes_path, tpl_deploy)
    real = [
        ln for ln in added
        if not (NOOP_OPS_LINE_RE.match(ln) and not OPS_REAL_SIGNAL_RE.search(ln))
    ]
    return bool(real)


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------
def cmd_init(args: argparse.Namespace) -> int:
    project_root = Path(args.project_root).resolve()
    profile = args.profile
    tpl_dir = TEMPLATES_ROOT / profile
    if not tpl_dir.is_dir():
        print(f"ERROR: Template directory not found: {tpl_dir}", file=sys.stderr)
        return 1

    doc_target = args.doc_root or args.doc_dir or "doc"
    target_root = Path(doc_target)
    if not target_root.is_absolute():
        target_root = (project_root / target_root).resolve()
    if not is_path_within(target_root, project_root):
        print(f"ERROR: Target doc directory must stay inside project root: {target_root}", file=sys.stderr)
        return 1

    created: List[str] = []
    skipped: List[str] = []

    for src in sorted(tpl_dir.rglob("*")):
        rel = src.relative_to(tpl_dir)
        dst = target_root / rel
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() and not args.force:
            skipped.append(rel.as_posix())
            continue
        shutil.copy2(src, dst)
        created.append(rel.as_posix())

    print(f"PASS: Initialized documentation layout (profile={profile}) -> {target_root}")
    print(f"  Created/written: {len(created)} files")
    if skipped:
        print(f"  Skipped existing: {len(skipped)} files (pass --force to overwrite)")
    return 0


def _join_doc_rel(doc_root_rel: str, sub: str) -> str:
    """Join doc_root relative path with a sub-path cleanly (compatible with `--doc-root .`, never emits `./...`)."""
    clean_sub = sub.strip("/")
    if not doc_root_rel or doc_root_rel == ".":
        return clean_sub
    return f"{doc_root_rel.strip('/')}/{clean_sub}".strip("/")


def cmd_audit(args: argparse.Namespace) -> int:
    project_root = Path(args.project_root).resolve()
    mode, doc_root, cfg, extras = discover_project_doc(project_root, args.doc_root)

    print("=== GodKey Documentation Audit ===")
    print(f"Project root: {project_root}")
    print(f"Detected mode: {mode}")

    if mode == "uninitialized":
        print("Docs root: No GodKey documentation detected and no existing source codebase found.")
        print("Next step: Ask the user to choose 'full' or 'lite', then run:")
        print(f"  python \"{Path(__file__).resolve()}\" init --profile full|lite --project-root \"{project_root}\"")
        return 0

    if mode == "external":
        existing_docs: List[str] = []
        for name in ("README.md", "AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md", "docs", "doc"):
            if (project_root / name).exists():
                existing_docs.append(name)
        print("Docs root: No GodKey layout detected; switching to [external] mode automatically.")
        print(f"Existing repo docs: {', '.join(existing_docs) if existing_docs else '(none at repo root)'}")
        print("Strategy: Do not inject foreign folders; keep full anti-hallucination workflow and sync existing repo docs.")
        return 0

    assert doc_root is not None and cfg is not None
    print(f"Docs root: {doc_root}")
    if extras:
        extra_str = ", ".join(p.name for p in extras)
        print(f"WARN: Multiple candidate doc roots detected (others: {extra_str}). Pass `--doc-root <dir>` to target another.")

    print("\n--- Static Truth Layer ---")
    items = FULL_STATIC_ITEMS if mode == "full" else LITE_STATIC_ITEMS
    tpl_root = TEMPLATES_ROOT / mode
    for item in items:
        is_spec = item in ("06-standards", "03-standards.md")
        status = inspect_static_item(doc_root / item, tpl_root / item, is_default_spec=is_spec)
        print(f"  {item:<30} [{status}]")

    changes_dir_name = cfg["changesDir"]
    changes_root = doc_root / changes_dir_name
    doc_root_rel = to_posix_rel(doc_root, project_root)
    local_only_tag = ""
    if doc_root_rel is not None:
        changes_rel = _join_doc_rel(doc_root_rel, changes_dir_name)
        if is_active_progress_local_only(project_root, changes_rel) or is_hotfix_local_only(
            project_root, f"{changes_rel}/hotfix-log.md"
        ):
            local_only_tag = " [local-only, ignored by .gitignore]"
    print(f"\n--- Dynamic Change Layer ({changes_dir_name}/){local_only_tag} ---")
    if not changes_root.is_dir():
        print("  ERROR: Dynamic changes directory is missing")
        return 1

    pkgs = list_state_packages(changes_root)
    for key in ("draft", "active", "paused"):
        label = STATE_DIRS[key]
        names = [p.name for p in pkgs[key]]
        print(f"  {label}/ ({len(names)})" + (": " + ", ".join(names) if names else ": (empty)"))

    archived = pkgs["archive"]
    recent = [p.name for p in archived[-3:]]
    print(f"  {STATE_DIRS['archive']}/ ({len(archived)})" + (f" — recent: {', '.join(recent)}" if recent else ": (empty)"))

    hotfix_file = changes_root / "hotfix-log.md"
    print(f"  hotfix-log.md: {'present' if hotfix_file.is_file() else 'MISSING'}")
    for line in format_quality_config_summary(cfg):
        print(line)
    for line in format_orchestration_config_summary(cfg, project_root=project_root, doc_root=doc_root):
        print(line)
    return 0


def cmd_new(args: argparse.Namespace) -> int:
    project_root = Path(args.project_root).resolve()
    mode, doc_root, cfg, _ = discover_project_doc(project_root, args.doc_root)
    if mode not in ("full", "lite") or doc_root is None or cfg is None:
        print(f"ERROR: Cannot create change package in mode '{mode}'. Run `init` first.", file=sys.stderr)
        return 1

    state_key = STATE_ALIASES.get(args.state.lower())
    if state_key not in ("draft", "active"):
        print("ERROR: Initial state must be 'draft' (01-draft) or 'active' (02-active).", file=sys.stderr)
        return 1

    try:
        display_name = strip_leading_date_prefix(args.name)
        feature_name = sanitize_name(display_name)
        date_part = validate_date_str(args.date) if args.date else today_str()
    except ValueError as exc:
        print(f"ERROR: Invalid argument: {exc}", file=sys.stderr)
        return 1

    changes_root = doc_root / cfg["changesDir"]

    for st in ("draft", "active", "paused"):
        for p in list_state_packages(changes_root).get(st, []):
            if p.name.endswith(f"_{feature_name}") or p.name == f"{date_part}_{feature_name}":
                print(
                    f"ERROR: An unarchived package with the same name already exists: {STATE_DIRS[st]}/{p.name}. "
                    "Resume, pause, or archive it first.",
                    file=sys.stderr,
                )
                return 1

    base_folder = f"{date_part}_{feature_name}"
    folder_name = base_folder
    archive_dir = changes_root / STATE_DIRS["archive"]
    seq = 2
    while (archive_dir / folder_name).exists():
        folder_name = f"{base_folder}-{seq}"
        seq += 1

    state_root = changes_root / STATE_DIRS[state_key]
    target_dir = (state_root / folder_name).resolve()
    if not is_path_within(target_dir, state_root):
        print(f"ERROR: Unsafe target path (path traversal detected): {target_dir}", file=sys.stderr)
        return 1

    tpl_pkg = TEMPLATES_ROOT / "change-package"
    base_commit = get_head_commit(project_root)

    replacements = {
        "{{FEATURE_NAME}}": display_name,
        "{{DATE}}": date_part,
        "{{BASE_COMMIT}}": base_commit or "none",
        "{{PACKAGE_DIR}}": f"{STATE_DIRS[state_key]}/{folder_name}",
    }

    if args.type == "review":
        target_dir.mkdir(parents=True, exist_ok=True)
        review_src = tpl_pkg / "04-review.md"
        content = review_src.read_text(encoding="utf-8")
        for k, v in replacements.items():
            content = content.replace(k, v)
        content = f"<!-- godkey-package-type: review -->\n{content}"
        (target_dir / "04-review.md").write_text(content, encoding="utf-8")
        print(f"PASS: Created standalone review package -> {target_dir}")
        return 0

    for src in sorted(tpl_pkg.rglob("*")):
        rel = src.relative_to(tpl_pkg)
        dst = target_dir / rel
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        content = src.read_text(encoding="utf-8")
        for k, v in replacements.items():
            content = content.replace(k, v)
        dst.write_text(content, encoding="utf-8")

    print(f"PASS: Created feature package -> {target_dir}")
    if base_commit:
        print(f"  Recorded baseline commit (godkey-base-commit): {base_commit}")
    return 0


def cmd_move(args: argparse.Namespace) -> int:
    project_root = Path(args.project_root).resolve()
    mode, doc_root, cfg, _ = discover_project_doc(project_root, args.doc_root)
    if mode not in ("full", "lite") or doc_root is None or cfg is None:
        print(f"ERROR: Cannot move package in mode '{mode}'.", file=sys.stderr)
        return 1

    target_key = STATE_ALIASES.get(args.target.lower())
    if target_key == "archive":
        print("ERROR: Direct move to archive is forbidden. Use `archive` to pass the static sync gate.", file=sys.stderr)
        return 1
    if target_key not in ("draft", "active", "paused"):
        print("ERROR: Target state must be draft, active, or paused.", file=sys.stderr)
        return 1

    changes_root = doc_root / cfg["changesDir"]
    cur_state, pkg_dir, matches = find_package(changes_root, args.package)
    if pkg_dir is None or cur_state is None:
        if len(matches) > 1:
            print("ERROR: Multiple packages matched; specify a more exact name:", file=sys.stderr)
            for st, p in matches:
                print(f"  - {STATE_DIRS[st]}/{p.name}", file=sys.stderr)
        else:
            print(f"ERROR: Package not found in unarchived states: {args.package}", file=sys.stderr)
        return 1

    if cur_state == target_key:
        print(f"INFO: Package already in {STATE_DIRS[target_key]}/{pkg_dir.name}.")
        return 0

    dest_dir = changes_root / STATE_DIRS[target_key] / pkg_dir.name
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    if dest_dir.exists():
        print(f"ERROR: Destination already exists: {dest_dir}", file=sys.stderr)
        return 1

    shutil.move(str(pkg_dir), str(dest_dir))

    prog = dest_dir / "02-progress.md"
    if prog.is_file():
        reason_suffix = f" (reason: {args.reason})" if args.reason else ""
        note = f"\n### {now_str()} — State Transition\n- State transition: `{STATE_DIRS[cur_state]}` -> `{STATE_DIRS[target_key]}`{reason_suffix}\n"
        with prog.open("a", encoding="utf-8") as fh:
            fh.write(note)

    print(f"PASS: Moved `{pkg_dir.name}`: {STATE_DIRS[cur_state]} -> {STATE_DIRS[target_key]}")
    return 0


def cmd_hotfix(args: argparse.Namespace) -> int:
    project_root = Path(args.project_root).resolve()
    mode, doc_root, cfg, _ = discover_project_doc(project_root, args.doc_root)
    if mode not in ("full", "lite") or doc_root is None or cfg is None:
        print(f"ERROR: Cannot record hotfix in mode '{mode}'.", file=sys.stderr)
        return 1

    changes_root = doc_root / cfg["changesDir"]
    hotfix_path = changes_root / "hotfix-log.md"
    hotfix_path.parent.mkdir(parents=True, exist_ok=True)
    if not hotfix_path.exists():
        hotfix_path.write_text("# Hotfix Log\n\n---\n", encoding="utf-8")

    files_list = [f.strip() for f in args.files.split(",") if f.strip()]
    files_md = ", ".join(f"`{f}`" for f in files_list) if files_list else "(unspecified)"
    entry = (
        f"\n## {today_str()} — {args.title.strip()}\n"
        f"- **Symptom**: {args.symptom.strip()}\n"
        f"- **Root cause**: {args.root_cause.strip()}\n"
        f"- **Files**: {files_md}\n"
        f"- **Verification**: {args.verify.strip()}\n"
    )
    with hotfix_path.open("a", encoding="utf-8") as fh:
        fh.write(entry)

    print(f"PASS: Appended hotfix record -> {hotfix_path}")
    return 0


def evaluate_sync(
    project_root: Path,
    doc_root: Optional[Path],
    mode: str,
    cfg: Optional[Dict],
    package_dir: Optional[Path] = None,
    staged: bool = False,
    base_ref: Optional[str] = None,
    gate_mode: str = "archive",
    meta: Optional[Dict] = None,
) -> Tuple[bool, List[str], List[str], List[str]]:
    infos: List[str] = []
    warnings: List[str] = []
    failures: List[str] = []

    if not is_git_repo(project_root):
        if meta is not None:
            meta["changed_paths"] = None
            meta["is_pure_docs"] = False
            meta["staged_worktree_dirty"] = False
        infos.append(f"Gate mode: {gate_mode} | Project mode: {mode} | Diff source: non-git")
        warnings.append("Non-Git directory: cannot verify static doc sync via git diff automatically; please review static snapshots manually.")
        return True, infos, warnings, failures

    effective_base = base_ref
    if not staged and not effective_base and package_dir is not None:
        recorded = read_base_commit(package_dir)
        if recorded:
            if commit_exists(project_root, recorded):
                effective_base = recorded
            else:
                warnings.append(
                    f"Recorded baseline commit `{recorded}` not found in Git history (rebased/amended); "
                    "falling back to working tree / latest commit. Pass `--base <commit>` if needed."
                )

    diff_source, entries, tree_baseline, _ = collect_changed_files(
        project_root, staged=staged, base_ref=effective_base
    )
    infos.append(f"Gate mode: {gate_mode} | Project mode: {mode} | Diff source: {diff_source} ({len(entries)} files)")

    if diff_source == "HEAD~1..HEAD" and not package_dir and not base_ref:
        warnings.append("Working tree is clean; inspected only HEAD~1..HEAD. Pass `--package` or `--base` for multi-commit checks.")

    if mode == "external":
        code_files = [
            e.path for e in entries
            if Path(e.path).suffix.lower() in DEFAULT_CODE_EXTS and not is_test_path(e.path)
        ]
        md_files = [e.path for e in entries if e.path.lower().endswith(".md") and e.status != "D"]
        if code_files and not md_files:
            warnings.append(
                f"External repo mode: {len(code_files)} code files changed with no Markdown updates; verify whether existing README/docs need syncing."
            )
        return True, infos, warnings, failures

    if mode not in ("full", "lite") or doc_root is None or cfg is None:
        warnings.append(f"Project mode is '{mode}'; skipping static sync gate.")
        return True, infos, warnings, failures

    doc_root_rel = to_posix_rel(doc_root, project_root)
    if doc_root_rel is None:
        failures.append(f"Docs directory is outside project root: {doc_root}")
        return False, infos, warnings, failures

    changes_rel = _join_doc_rel(doc_root_rel, cfg["changesDir"])
    hotfix_rel = f"{changes_rel}/hotfix-log.md"
    cfg_file_rel = _join_doc_rel(doc_root_rel, ".godkey.json")
    changes_root = doc_root / cfg["changesDir"]
    hotfix_local_only = is_hotfix_local_only(project_root, hotfix_rel)
    active_local_only = is_active_progress_local_only(project_root, changes_rel, package_dir)
    if hotfix_local_only or active_local_only:
        scope_parts = []
        if active_local_only:
            scope_parts.append("active packages")
        if hotfix_local_only:
            scope_parts.append("hotfix-log.md")
        infos.append(
            f"Note: Dynamic changes ({' & '.join(scope_parts)}) are gitignored and untracked; falling back to local disk verification."
        )
    hints = cfg.get("codePathHints", {})
    sync_rules = cfg.get("staticSyncRules", {})

    root_static_prefixes: Set[str] = set()
    if doc_root_rel == ".":
        base_items = FULL_STATIC_ITEMS if mode == "full" else LITE_STATIC_ITEMS
        for it in base_items:
            root_static_prefixes.add(it.strip("/"))
        for rule_list in sync_rules.values():
            if isinstance(rule_list, list):
                for pat in rule_list:
                    p_clean = str(pat).replace("\\", "/").strip("/")
                    if p_clean:
                        root_static_prefixes.add(p_clean)

    static_docs_changed: List[str] = []
    dynamic_docs_changed: List[str] = []
    code_files: List[str] = []
    test_files: List[str] = []
    non_doc_changed_paths: List[str] = []
    db_triggers: List[str] = []
    ops_triggers: List[str] = []
    arch_triggers: List[str] = []
    added_code_paths: List[str] = []
    dynamic_waiver_candidates: List[str] = []
    pure_doc_exts = {".md", ".markdown", ".mdx", ".rst", ".txt", ".adoc"}
    pure_doc_names = {"LICENSE", "NOTICE", "AUTHORS", "CHANGELOG", "COPYING"}

    for entry in entries:
        rel = entry.path
        if rel == cfg_file_rel:
            continue

        if rel == changes_rel or rel.startswith(f"{changes_rel}/"):
            if entry.status != "D":
                dynamic_docs_changed.append(rel)
                if rel.endswith("/02-progress.md") or rel == hotfix_rel:
                    dynamic_waiver_candidates.append(rel)
            continue

        if doc_root_rel == ".":
            is_static_doc_rel = any(rel == pref or rel.startswith(f"{pref}/") for pref in root_static_prefixes)
        else:
            is_static_doc_rel = rel == doc_root_rel or rel.startswith(f"{doc_root_rel}/")

        if is_static_doc_rel:
            fname = Path(rel).name
            if entry.status == "D":
                warnings.append(f"Static doc deleted (does not satisfy sync): {rel}")
                continue
            if fname.startswith("_") or fname == ".gitkeep":
                continue
            if not has_non_whitespace_change(
                project_root,
                rel,
                entry.status,
                diff_source=diff_source,
                mode=mode,
                doc_root_rel=doc_root_rel,
                staged=staged,
                base_ref=effective_base,
            ):
                warnings.append(f"Ignored whitespace-only or untouched-template static doc change: {rel}")
                continue
            static_docs_changed.append(rel)
            continue

        candidate_paths = [rel] + ([entry.old_path] if entry.old_path else [])
        for cp in candidate_paths:
            cp_path = Path(cp)
            if cp_path.suffix.lower() not in pure_doc_exts and cp_path.name.upper() not in pure_doc_names:
                non_doc_changed_paths.append(cp)

        if all(is_test_path(cp) for cp in candidate_paths):
            test_files.append(rel)
            continue

        for cp in candidate_paths:
            if matches_hints(cp, hints.get("db", [])):
                db_triggers.append(cp)
            if matches_hints(cp, hints.get("ops", [])):
                ops_triggers.append(cp)
            if matches_hints(cp, hints.get("arch", [])):
                arch_triggers.append(cp)

        if any(Path(cp).suffix.lower() in DEFAULT_CODE_EXTS for cp in candidate_paths):
            code_files.append(rel)
            if entry.status in ("A", "?", "R", "C"):
                added_code_paths.append(rel)

    if tree_baseline and commit_exists(project_root, tree_baseline) and added_code_paths:
        _, tree_out, _ = run_git(project_root, ["ls-tree", "-r", "--name-only", tree_baseline])
        existing_dirs_before: Set[str] = set()
        for f in tree_out.splitlines():
            mod = module_dir_of(f.strip())
            if mod:
                existing_dirs_before.add(mod)
        for af in added_code_paths:
            mod = module_dir_of(af)
            if mod and mod not in existing_dirs_before:
                arch_triggers.append(f"new-module-dir:{mod}")

    if package_dir is not None and (package_dir / "ops").is_dir():
        for ops_file in sorted((package_dir / "ops").rglob("*")):
            if not ops_file.is_file() or ops_file.name == ".gitkeep":
                continue
            if ops_file.name == "deploy-notes.md":
                if deploy_notes_has_real_changes(ops_file):
                    ops_triggers.append(f"ops/{ops_file.name} (rollout changes recorded)")
            elif ops_file.suffix.lower() == ".sql":
                db_triggers.append(f"ops/{ops_file.name}")
            else:
                ops_triggers.append(f"ops/{ops_file.name}")

    db_triggers = sorted(set(db_triggers))
    ops_triggers = sorted(set(ops_triggers))
    arch_triggers = sorted(set(arch_triggers))

    if package_dir is not None:
        waivers, invalid_waivers = parse_doc_waivers_from_files([package_dir / "02-progress.md"])
    else:
        waivers, invalid_waivers = parse_doc_waivers_from_diff(
            project_root,
            dynamic_waiver_candidates,
            diff_source=diff_source,
            staged=staged,
            base_ref=effective_base,
        )

    for bad in invalid_waivers:
        failures.append(f"Invalid waiver: {bad}")

    infos.append(
        f"Changes: code={len(code_files)} | tests={len(test_files)} | static_docs={len(static_docs_changed)} | dynamic_docs={len(dynamic_docs_changed)}"
    )

    if meta is not None:
        meta["changed_paths"] = sorted(set(non_doc_changed_paths))
        meta["is_pure_docs"] = len(non_doc_changed_paths) == 0
        staged_dirty = False
        if staged:
            dirty_tracked = run_git(project_root, ["diff", "--quiet"])[0] == 1
            rc_ut, ut_out, _ = run_git(project_root, ["ls-files", "--others", "--exclude-standard"])
            dirty_untracked = rc_ut == 0 and bool(ut_out.strip())
            staged_dirty = dirty_tracked or dirty_untracked
        meta["staged_worktree_dirty"] = staged_dirty

    scope_warnings, scope_failures = evaluate_scope_limits(
        code_files=code_files,
        test_files=test_files,
        cfg=cfg,
        gate_mode=gate_mode,
        module_dir_fn=module_dir_of,
    )
    warnings.extend(scope_warnings)
    failures.extend(scope_failures)

    if gate_mode == "hotfix":
        hotfix_limit = get_hotfix_max_files(cfg)
        if len(code_files) > hotfix_limit:
            limit_desc = "exceeds single-file hotfix scope" if hotfix_limit == 1 else f"exceeds hotfix limit ({hotfix_limit})"
            failures.append(
                f"Hotfix gate rejected: {len(code_files)} business code files modified ({', '.join(code_files[:5])}); "
                f"{limit_desc} — create a feature package instead."
            )
        if db_triggers or ops_triggers or arch_triggers:
            trig = db_triggers + ops_triggers + arch_triggers
            failures.append(
                f"Hotfix gate rejected: DB/ops/architecture change detected ({', '.join(trig[:5])}); "
                "use a standard feature package."
            )
        if code_files and hotfix_rel not in dynamic_docs_changed:
            if hotfix_local_only:
                ok_local, detail = has_local_hotfix_for_files(
                    changes_root / "hotfix-log.md",
                    code_files,
                    check_recent_date=(diff_source != "HEAD~1..HEAD"),
                )
                if ok_local:
                    infos.append(f"  OK Hotfix log (local disk check): {detail}")
                else:
                    failures.append(
                        f"Hotfix gate rejected: {detail}. Run `godkey_gate.py hotfix` to record this change."
                    )
            else:
                failures.append(f"Hotfix gate rejected: code changed without updating `{hotfix_rel}`. Run `godkey_gate.py hotfix` first.")
        return len(failures) == 0, infos, warnings, failures

    if not code_files and not db_triggers and not ops_triggers and not arch_triggers:
        infos.append("No code/DB/ops changes requiring static doc sync.")
        return len(failures) == 0, infos, warnings, failures

    if gate_mode == "commit":
        has_any_doc = bool(static_docs_changed or dynamic_docs_changed)
        if not has_any_doc and (active_local_only or hotfix_local_only):
            local_progs = find_local_active_progress(project_root, changes_root, package_dir) if active_local_only else []
            if local_progs:
                has_any_doc = True
                infos.append(
                    f"  OK Dynamic progress (local disk check): matched active package(s) {', '.join(local_progs)}"
                )
            elif hotfix_local_only and len(code_files) <= get_hotfix_max_files(cfg) and not db_triggers and not ops_triggers and not arch_triggers:
                ok_hf, detail_hf = has_local_hotfix_for_files(
                    changes_root / "hotfix-log.md",
                    code_files,
                    check_recent_date=(diff_source != "HEAD~1..HEAD"),
                )
                if ok_hf:
                    has_any_doc = True
                    infos.append(f"  OK Hotfix log (local disk check): {detail_hf}")
        if not has_any_doc:
            if active_local_only or hotfix_local_only:
                failures.append(
                    "Code modified with no static doc updates and no substantive local progress in gitignored dynamic dirs "
                    "(`02-active/*/02-progress.md` or matching `hotfix-log.md`). Record iteration progress before committing."
                )
            else:
                failures.append(
                    "Code modified without updating progress (`02-progress.md` / `hotfix-log.md`) or static docs. "
                    "Record iteration progress before committing."
                )
        else:
            pending: List[str] = []
            if code_files and not doc_rule_satisfied(static_docs_changed, doc_root_rel, sync_rules.get("featureDocs", [])):
                pending.extend(sync_rules.get("featureDocs", []))
            if db_triggers and not doc_rule_satisfied(static_docs_changed, doc_root_rel, sync_rules.get("dbDocs", [])):
                pending.extend(sync_rules.get("dbDocs", []))
            if ops_triggers and not doc_rule_satisfied(static_docs_changed, doc_root_rel, sync_rules.get("opsDocs", [])):
                pending.extend(sync_rules.get("opsDocs", []))
            if arch_triggers and not doc_rule_satisfied(static_docs_changed, doc_root_rel, sync_rules.get("archDocs", [])):
                pending.extend(sync_rules.get("archDocs", []))
            if pending:
                uniq = sorted(set(pending))
                warnings.append(f"WIP commit allowed; sync static docs before archiving: {', '.join(uniq)}")
        return len(failures) == 0, infos, warnings, failures

    checks = [
        ("featureDocs", "Feature Design Blueprints", bool(code_files), code_files[:5]),
        ("dbDocs", "Database Schema Snapshot", bool(db_triggers), db_triggers[:5]),
        ("opsDocs", "Deployment & Environments", bool(ops_triggers), ops_triggers[:5]),
        ("archDocs", "System Architecture & Stack", bool(arch_triggers), arch_triggers[:5]),
    ]

    if package_dir is not None:
        waiver_where = "package `02-progress.md`"
    elif active_local_only or hotfix_local_only:
        waiver_where = "package `02-progress.md` (pass `--package <pkg>` when dynamic dirs are gitignored)"
    else:
        waiver_where = "this change's progress log"

    for rule_key, label, triggered, evidence in checks:
        if not triggered:
            continue
        targets = sync_rules.get(rule_key, [])
        if doc_rule_satisfied(static_docs_changed, doc_root_rel, targets):
            infos.append(f"  OK {label} ({', '.join(targets)}): static doc sync detected")
        elif rule_key in waivers:
            warnings.append(f"  WAIVED [{rule_key} / {label}]: {waivers[rule_key]}")
        else:
            failures.append(
                f"{rule_key} not synced ({label}): changes detected in {', '.join(evidence)}, "
                f"but static targets {', '.join(targets)} have no substantive updates. "
                f"Update static docs or add an auditable waiver in {waiver_where}: "
                f"`<!-- doc-sync-waiver: {rule_key} | concrete reason (min 12 chars) -->`"
            )

    return len(failures) == 0, infos, warnings, failures


def cmd_check_sync(args: argparse.Namespace) -> int:
    project_root = Path(args.project_root).resolve()
    mode, doc_root, cfg, _ = discover_project_doc(project_root, args.doc_root)

    pkg_dir: Optional[Path] = None
    if args.package and doc_root is not None and cfg is not None:
        changes_root = doc_root / cfg["changesDir"]
        _, pkg_dir, _ = find_package(changes_root, args.package)
        if pkg_dir is None:
            print(f"ERROR: Package not found: {args.package}", file=sys.stderr)
            return 1

    sync_meta: Dict = {}
    passed, infos, warnings, failures = evaluate_sync(
        project_root=project_root,
        doc_root=doc_root,
        mode=mode,
        cfg=cfg,
        package_dir=pkg_dir,
        staged=args.staged,
        base_ref=args.base,
        gate_mode=args.mode,
        meta=sync_meta,
    )

    if mode in ("full", "lite") and cfg is not None:
        q_passed, q_infos, q_warnings, q_failures = run_quality_gates(
            project_root=project_root,
            cfg=cfg,
            gate_mode=args.mode,
            changed_paths=sync_meta.get("changed_paths"),
            is_pure_docs=bool(sync_meta.get("is_pure_docs", False)),
            staged_worktree_dirty=bool(sync_meta.get("staged_worktree_dirty", False)),
            force_run=False,
        )
        infos.extend(q_infos)
        warnings.extend(q_warnings)
        failures.extend(q_failures)
        passed = passed and q_passed

    for line in infos:
        print(line)
    for line in warnings:
        print(f"WARN: {line}")
    for line in failures:
        print(f"FAIL: {line}", file=sys.stderr)

    if passed:
        print("CHECK-SYNC PASS")
        return 0
    print("CHECK-SYNC FAIL", file=sys.stderr)
    return 1


def cmd_archive(args: argparse.Namespace) -> int:
    project_root = Path(args.project_root).resolve()
    mode, doc_root, cfg, _ = discover_project_doc(project_root, args.doc_root)
    if mode not in ("full", "lite") or doc_root is None or cfg is None:
        print(f"ERROR: Cannot run archive gate in mode '{mode}'.", file=sys.stderr)
        return 1

    if args.skip_git and is_git_repo(project_root):
        print("ERROR: `--skip-git` is forbidden inside a Git repository.", file=sys.stderr)
        return 1

    changes_root = doc_root / cfg["changesDir"]
    cur_state, pkg_dir, matches = find_package(changes_root, args.package, allowed_states=("draft", "active", "paused"))
    if pkg_dir is None or cur_state is None:
        if len(matches) > 1:
            print("ERROR: Multiple packages matched; specify a more exact name:", file=sys.stderr)
            for st, p in matches:
                print(f"  - {STATE_DIRS[st]}/{p.name}", file=sys.stderr)
        else:
            print(f"ERROR: Package not found: {args.package}", file=sys.stderr)
        return 1

    if cur_state != "active":
        print(
            f"ERROR: Package is in `{STATE_DIRS[cur_state]}/`; only packages in `{STATE_DIRS['active']}/` may be archived. "
            "Move it to active first.",
            file=sys.stderr,
        )
        return 1

    dest_dir = changes_root / STATE_DIRS["archive"] / pkg_dir.name
    if dest_dir.exists():
        print(f"ERROR: Archive destination already exists: {dest_dir}", file=sys.stderr)
        return 1

    tpl_pkg = TEMPLATES_ROOT / "change-package"
    pkg_type = read_package_type(pkg_dir)
    artifact_errors: List[str] = []
    artifact_notes: List[str] = []

    if pkg_type == "review":
        ok, err = has_substantive_artifact(pkg_dir / "04-review.md", tpl_pkg / "04-review.md")
        if not ok:
            print(f"FAIL: Standalone review archive rejected: {err}", file=sys.stderr)
            return 1
        print("  OK Standalone review 04-review.md: substantive report present")
    else:
        for req_name in ("01-plan.md", "02-progress.md"):
            ok, err = has_substantive_artifact(pkg_dir / req_name, tpl_pkg / req_name)
            if not ok:
                artifact_errors.append(err)

        for opt_name, waiver_kind in (("03-test.md", "test"), ("04-review.md", "review")):
            fpath = pkg_dir / opt_name
            if not fpath.is_file():
                artifact_errors.append(f"Missing required file: {opt_name}")
                continue
            ok, err = has_substantive_artifact(fpath, tpl_pkg / opt_name)
            waiver = parse_artifact_waiver(fpath, waiver_kind)
            if ok:
                closure_errs = check_archive_artifact_closure(fpath, waiver_kind)
                if closure_errs:
                    artifact_errors.extend(closure_errs)
                else:
                    artifact_notes.append(f"  OK {opt_name}: filled & closure verified")
            elif waiver:
                artifact_notes.append(f"  WAIVED [{waiver_kind} / {opt_name}]: {waiver}")
            else:
                artifact_errors.append(
                    f"{err}, and no valid waiver (`<!-- artifact-waiver: {waiver_kind} | concrete reason (min 12 chars) -->`)"
                )

        if artifact_errors:
            print("=== Archive Gate: Artifact Check Failed ===", file=sys.stderr)
            for err in artifact_errors:
                print(f"FAIL: {err}", file=sys.stderr)
            return 1

        for note in artifact_notes:
            print(note)

        sync_meta: Dict = {}
        passed, infos, warnings, failures = evaluate_sync(
            project_root=project_root,
            doc_root=doc_root,
            mode=mode,
            cfg=cfg,
            package_dir=pkg_dir,
            staged=False,
            base_ref=args.base,
            gate_mode="archive",
            meta=sync_meta,
        )
        q_passed, q_infos, q_warnings, q_failures = run_quality_gates(
            project_root=project_root,
            cfg=cfg,
            gate_mode="archive",
            changed_paths=sync_meta.get("changed_paths"),
            is_pure_docs=False,
            staged_worktree_dirty=False,
            force_run=True,
        )
        infos.extend(q_infos)
        warnings.extend(q_warnings)
        failures.extend(q_failures)
        passed = passed and q_passed

        for line in infos:
            print(line)
        for line in warnings:
            print(f"WARN: {line}")
        if not passed:
            for line in failures:
                print(f"FAIL: {line}", file=sys.stderr)
            print("ARCHIVE FAIL: Gate checks failed (static doc sync / scope limits / quality gates); refusing to move into 99-archive/.", file=sys.stderr)
            return 1

    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(pkg_dir), str(dest_dir))

    prog = dest_dir / "02-progress.md"
    if prog.is_file():
        with prog.open("a", encoding="utf-8") as fh:
            fh.write(
                f"\n### {now_str()} — Gate Verified & Archived\n"
                f"- Passed `godkey_gate.py archive` and moved to `{STATE_DIRS['archive']}/{pkg_dir.name}`\n"
            )

    print(f"ARCHIVE PASS: `{pkg_dir.name}` verified and archived -> {dest_dir}")
    return 0


HOOK_MARKER = "# GODKEY-SKILL-MANAGED-HOOK"


def _escape_posix_dquote(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")


def cmd_install_hook(args: argparse.Namespace) -> int:
    project_root = Path(args.project_root).resolve()
    if not is_git_repo(project_root):
        print(f"ERROR: Not a Git repository: {project_root}", file=sys.stderr)
        return 1

    # Validate --doc-root and existing .godkey.json BEFORE writing pre-commit hook
    discover_project_doc(project_root, args.doc_root)

    code, out, err = run_git(project_root, ["rev-parse", "--git-path", "hooks/pre-commit"])
    if code != 0 or not out.strip():
        print(f"ERROR: Could not locate Git hooks path: {err.strip()}", file=sys.stderr)
        return 1

    hook_path = Path(out.strip())
    if not hook_path.is_absolute():
        hook_path = (project_root / hook_path).resolve()
    hook_path.parent.mkdir(parents=True, exist_ok=True)

    if hook_path.exists() and not args.force:
        existing = hook_path.read_text(encoding="utf-8", errors="replace")
        if HOOK_MARKER not in existing:
            print(
                f"ERROR: Custom pre-commit hook already exists at {hook_path}. Inspect it or pass --force.",
                file=sys.stderr,
            )
            return 1

    script_posix = _escape_posix_dquote(Path(__file__).resolve().as_posix()).replace("}", "\\}")
    norm_doc_root = normalize_doc_root_arg(project_root, args.doc_root)
    doc_root_flag = f' --doc-root "{_escape_posix_dquote(norm_doc_root)}"' if norm_doc_root else ""
    hook_body = f"""#!/usr/bin/env sh
{HOOK_MARKER}
# Cross-harness pre-commit check verifying progress / static doc sync

GATE_SCRIPT="${{GODKEY_GATE_SCRIPT:-{script_posix}}}"
if [ ! -f "$GATE_SCRIPT" ]; then
  echo "[godkey-hook] Gate script not found: $GATE_SCRIPT (set GODKEY_GATE_SCRIPT if moved)" >&2
  exit 0
fi

if python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >/dev/null 2>&1; then
  PY_CMD="python3"
elif python -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >/dev/null 2>&1; then
  PY_CMD="python"
elif py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >/dev/null 2>&1; then
  PY_CMD="py -3"
else
  echo "[godkey-hook] No working Python 3.8+ interpreter found; skipping check" >&2
  exit 0
fi

REPO_ROOT="$(git rev-parse --show-toplevel)"
$PY_CMD "$GATE_SCRIPT" check-sync --staged --mode {args.mode} --project-root "$REPO_ROOT"{doc_root_flag}
"""
    hook_path.write_text(hook_body, encoding="utf-8", newline="\n")
    try:
        os.chmod(hook_path, 0o755)
    except OSError:
        pass

    print(f"PASS: Installed Git pre-commit hook (mode={args.mode}) -> {hook_path}")
    return 0


def cmd_guard(args: argparse.Namespace) -> int:
    return handle_guard_event(
        harness=args.harness,
        event=args.event,
        cli_project_root=args.project_root,
        explicit_doc_root=args.doc_root,
        skill_root=SKILL_ROOT,
        code_exts=DEFAULT_CODE_EXTS,
        active_state_dir=STATE_DIRS["active"],
        discover_fn=discover_project_doc,
        evaluate_sync_fn=evaluate_sync,
        run_quality_gates_fn=run_quality_gates,
    )


def cmd_install_harness_hooks(args: argparse.Namespace) -> int:
    project_root = Path(args.project_root).resolve()
    if not project_root.is_dir():
        print(f"ERROR: Target project directory does not exist: {project_root}", file=sys.stderr)
        return 1

    # Validate --doc-root and existing .godkey.json BEFORE writing hook files
    mode, _, cfg, _ = discover_project_doc(project_root, args.doc_root)
    require_archive_approval = bool((cfg or {}).get("guard", {}).get("requireArchiveApproval", False))

    try:
        written, fell_back = install_harness_hooks(
            project_root=project_root,
            script_path=Path(__file__).resolve(),
            harness=args.harness,
            doc_root=args.doc_root,
            portable=args.portable,
            script_path_override=args.script_path,
            require_archive_approval=require_archive_approval,
        )
    except (ValueError, json.JSONDecodeError, OSError) as exc:
        print(f"ERROR: Failed to install harness hooks: {exc}", file=sys.stderr)
        return 1

    for p in written:
        print(f"PASS: Installed engine-level harness guard (harness={args.harness}) -> {p}")
    if fell_back:
        print(
            "WARNING: Script path lies outside both project root and home directory; `--portable` fell back to the local path. "
            "Pass `--script-path` to write a shared team path (e.g., `~/.agents/skills/godkey-skill/scripts/godkey_gate.py`)."
        )
    if mode not in ("full", "lite"):
        print("INFO: No `.godkey.json` detected yet; guards will activate automatically once initialized.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="godkey_gate.py",
        description="GodKey Skill deterministic doc audit, change-package state machine, and static sync gate",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--project-root", default=".", help="Target project root directory (default: .)")
        p.add_argument("--doc-root", default=None, help="Explicit documentation directory path (optional)")

    p_init = sub.add_parser("init", help="Initialize full or lite documentation templates")
    p_init.add_argument("--profile", choices=("full", "lite"), required=True, help="Documentation profile")
    p_init.add_argument("--doc-root", default=None, help="Target docs directory (default: doc)")
    p_init.add_argument("--doc-dir", default=None, help="Alias for --doc-root")
    p_init.add_argument("--project-root", default=".", help="Target project root")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing files")
    p_init.set_defaults(func=cmd_init)

    p_audit = sub.add_parser("audit", help="Audit static doc status and 4-state change packages")
    add_common(p_audit)
    p_audit.set_defaults(func=cmd_audit)

    p_new = sub.add_parser("new", help="Create a new feature package or standalone review package")
    add_common(p_new)
    p_new.add_argument("name", help="Short descriptive feature name, e.g. export-users-excel")
    p_new.add_argument("--state", default="active", help="Initial state: draft or active (default)")
    p_new.add_argument("--type", choices=("feature", "review"), default="feature", help="Package type")
    p_new.add_argument("--date", default=None, help="Override date prefix (YYYY-MM-DD)")
    p_new.set_defaults(func=cmd_new)

    p_move = sub.add_parser("move", help="Move a package across draft / active / paused (cannot bypass archive)")
    add_common(p_move)
    p_move.add_argument("package", help="Package folder name or unique substring")
    p_move.add_argument("target", help="Target state: draft / active / paused")
    p_move.add_argument("--reason", default="", help="Reason for transition (e.g. pause rationale)")
    p_move.set_defaults(func=cmd_move)

    p_hotfix = sub.add_parser("hotfix", help="Append a single-file hotfix record to hotfix-log.md")
    add_common(p_hotfix)
    p_hotfix.add_argument("--title", required=True, help="Hotfix title")
    p_hotfix.add_argument("--symptom", required=True, help="Observed symptom")
    p_hotfix.add_argument("--root-cause", required=True, help="Root cause")
    p_hotfix.add_argument("--files", required=True, help="Comma-separated modified files")
    p_hotfix.add_argument("--verify", required=True, help="Verification command & result")
    p_hotfix.set_defaults(func=cmd_hotfix)

    p_check = sub.add_parser("check-sync", help="Verify static doc sync against git diff and package ops/")
    add_common(p_check)
    p_check.add_argument("--package", default=None, help="Target package for baseline commit & ops/ inspection")
    p_check.add_argument("--base", default=None, help="Explicit Git baseline ref")
    p_check.add_argument("--staged", action="store_true", help="Inspect staged changes only (for pre-commit)")
    p_check.add_argument(
        "--mode",
        choices=("archive", "commit", "strict", "hotfix"),
        default="archive",
        help="archive / commit / strict / hotfix",
    )
    p_check.set_defaults(func=cmd_check_sync)

    p_arch = sub.add_parser("archive", help="Verify artifacts + static sync gate, then move to 99-archive/")
    add_common(p_arch)
    p_arch.add_argument("package", help="Active package folder name or unique substring")
    p_arch.add_argument("--base", default=None, help="Explicit Git baseline ref")
    p_arch.add_argument("--skip-git", action="store_true", help="Non-Git directory only (rejected inside Git repos)")
    p_arch.set_defaults(func=cmd_archive)

    p_hook = sub.add_parser("install-hook", help="Install portable Git pre-commit hook")
    add_common(p_hook)
    p_hook.add_argument("--mode", choices=("commit", "strict"), default="commit", help="Hook strictness")
    p_hook.add_argument("--force", action="store_true", help="Overwrite existing non-godkey hook")
    p_hook.set_defaults(func=cmd_install_hook)

    p_guard = sub.add_parser("guard", help="Cross-harness engine lifecycle guard (for Antigravity hooks.json / Claude Code settings.json)")
    p_guard.add_argument("--harness", choices=("antigravity", "claude-code"), required=True, help="Target harness")
    p_guard.add_argument(
        "--event",
        choices=("pre-invocation", "pre-tool", "stop", "compact-recovery", "subagent-start"),
        required=True,
        help="Lifecycle hook event",
    )
    p_guard.add_argument("--project-root", default=None, help="Explicit project root (auto-resolved from stdin cwd/workspacePaths when omitted)")
    p_guard.add_argument("--doc-root", default=None, help="Explicit docs root (optional for multi-module repos)")
    p_guard.set_defaults(func=cmd_guard)

    p_hh = sub.add_parser("install-harness-hooks", help="Non-destructively install Antigravity (.agents/hooks.json) / Claude Code (.claude/settings.json) guards")
    add_common(p_hh)
    p_hh.add_argument("--harness", choices=("antigravity", "claude-code", "all"), default="all", help="Target harness: antigravity / claude-code / all (default)")
    p_hh.add_argument("--portable", action="store_true", help="Emit team-portable commands (repo-relative or cross-platform home runner) using generic `python`")
    p_hh.add_argument("--script-path", default=None, help="Explicitly override the `godkey_gate.py` path written into hook configs")
    p_hh.set_defaults(func=cmd_install_harness_hooks)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except GateConfigError as exc:
        print(f"ERROR: Config/Gate violation: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
