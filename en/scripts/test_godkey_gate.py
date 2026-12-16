#!/usr/bin/env python3
"""Real-Git end-to-end integration and regression tests for the English GodKey Gate CLI."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GATE_SCRIPT = Path(__file__).resolve().parent / "godkey_gate.py"


def run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(GATE_SCRIPT), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def run_git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotepath=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def init_git_repo(repo: Path) -> None:
    run_git(repo, "init")
    run_git(repo, "config", "user.name", "Test User")
    run_git(repo, "config", "user.email", "test@example.com")


def fill_feature_artifacts(pkg: Path, title: str = "sample-feature") -> None:
    (pkg / "01-plan.md").write_text(
        f"# Plan: {title}\n\n## Objectives\n- Deliver {title} cleanly with strict layering boundaries\n- Update target service module and add integration tests\n- Acceptance criteria: real-chain tests green\n",
        encoding="utf-8",
    )
    prog_path = pkg / "02-progress.md"
    base_line = ""
    if prog_path.is_file():
        for ln in prog_path.read_text(encoding="utf-8").splitlines():
            if "godkey-base-commit:" in ln:
                base_line = ln
                break
    prog_path.write_text(
        f"# Progress: {title}\n\n{base_line}\n\n"
        f"## Pre-Change Snapshot\n- Previous implementation lacked {title} support\n\n"
        f"## Iteration Log\n- Implemented {title} core behavior and verified callers\n- Cleaned up unused helpers and verified layering\n\n"
        f"## Static Doc Sync Record\n- Synchronized feature blueprints and schema snapshots\n",
        encoding="utf-8",
    )
    (pkg / "03-test.md").write_text(
        f"# Testing: {title}\n\n## Report\n- Executed real-chain unit and integration tests covering happy, null, and error paths\n- Result: all test cases passed without skips\n",
        encoding="utf-8",
    )
    (pkg / "04-review.md").write_text(
        f"# Review: {title}\n\n## Findings\n- Verified all five dimensions across modified files with zero layering breaches\n- Pattern spread checked sibling modules with zero value-semantics bugs found\n",
        encoding="utf-8",
    )


class TestEnglishGodKeyGate(unittest.TestCase):
    def test_audit_discovery_and_fresh_template_accuracy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            res = run_cli("audit", "--project-root", str(root), cwd=root)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("Detected mode: uninitialized", res.stdout)

            # Minimal empty repo README + .gitignore with zero source stays uninitialized
            (root / "README.md").write_text("# My Repo\n", encoding="utf-8")
            (root / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
            res_empty = run_cli("audit", "--project-root", str(root), cwd=root)
            self.assertIn("Detected mode: uninitialized", res_empty.stdout)

            # Nested source directory detected as external
            (root / "services" / "order").mkdir(parents=True)
            (root / "services" / "order" / "main.py").write_text("print('order')\n", encoding="utf-8")
            res_ext = run_cli("audit", "--project-root", str(root), cwd=root)
            self.assertIn("Detected mode: external", res_ext.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            full_repo = Path(tmp) / "full"
            full_repo.mkdir()
            run_cli("init", "--profile", "full", "--project-root", str(full_repo), cwd=full_repo)
            res_full = run_cli("audit", "--project-root", str(full_repo), cwd=full_repo)
            self.assertEqual(res_full.returncode, 0)
            self.assertNotIn("[READY]", res_full.stdout)
            self.assertIn("DEFAULT_STANDARDS", res_full.stdout)

            lite_repo = Path(tmp) / "lite"
            lite_repo.mkdir()
            run_cli("init", "--profile", "lite", "--project-root", str(lite_repo), cwd=lite_repo)
            res_lite = run_cli("audit", "--project-root", str(lite_repo), cwd=lite_repo)
            self.assertEqual(res_lite.returncode, 0)
            self.assertNotIn("[READY]", res_lite.stdout)
            self.assertIn("02-architecture-and-design.md", res_lite.stdout)
            self.assertIn("TEMPLATE_ONLY", res_lite.stdout)

            multi = Path(tmp) / "multi"
            multi.mkdir()
            run_cli("init", "--profile", "lite", "--doc-root", "backend_doc", "--project-root", str(multi), cwd=multi)
            run_cli("init", "--profile", "lite", "--doc-root", "frontend_doc", "--project-root", str(multi), cwd=multi)
            res_multi = run_cli("audit", "--project-root", str(multi), cwd=multi)
            self.assertEqual(res_multi.returncode, 0)
            self.assertIn("frontend_doc", res_multi.stdout)

            res_oob = run_cli("audit", "--doc-root", "../outside", "--project-root", str(multi), cwd=multi)
            self.assertNotEqual(res_oob.returncode, 0)
            self.assertNotIn("Traceback", res_oob.stderr)

            (multi / "backend_doc" / ".godkey.json").write_text("{bad json", encoding="utf-8")
            res_bad = run_cli("audit", "--doc-root", "backend_doc", "--project-root", str(multi), cwd=multi)
            self.assertNotEqual(res_bad.returncode, 0)
            self.assertNotIn("Traceback", res_bad.stderr)

    def test_matches_hints_new_module_and_rename_tracking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "existing.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "src" / "models").mkdir()
            (repo / "src" / "models" / "user.py").write_text("class User: pass\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            # Adding src/helper.py in existing dir must not falsely trigger archDocs
            run_cli("new", "helper-util", "--state", "active", "--project-root", str(repo), cwd=repo)
            (repo / "src" / "helper.py").write_text("def fmt(v): return str(v)\n", encoding="utf-8")
            (repo / "doc" / "04-feature-design" / "helper.md").write_text("# Helper\n\nString formatting utility.\n", encoding="utf-8")
            res_ok = run_cli("check-sync", "--package", "helper-util", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)

            # New module directory src/billing/invoice.py triggers archDocs
            (repo / "src" / "billing").mkdir()
            (repo / "src" / "billing" / "invoice.py").write_text("def bill(): return 1\n", encoding="utf-8")
            res_arch = run_cli("check-sync", "--package", "helper-util", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_arch.returncode, 0)
            self.assertIn("archDocs", res_arch.stderr)

            # Common DB/ops/arch filenames must trigger
            (repo / "src" / "models.py").write_text("class Order: pass\n", encoding="utf-8")
            (repo / "src" / "user_schema.py").write_text("class S: pass\n", encoding="utf-8")
            (repo / "compose.yml").write_text("services: {}\n", encoding="utf-8")
            (repo / ".env.sample").write_text("FOO=bar\n", encoding="utf-8")
            (repo / "uv.lock").write_text("version = 1\n", encoding="utf-8")
            res_hints = run_cli("check-sync", "--package", "helper-util", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_hints.returncode, 0)
            self.assertIn("dbDocs", res_hints.stderr)
            self.assertIn("opsDocs", res_hints.stderr)
            self.assertIn("archDocs", res_hints.stderr)

            # git mv preserves old path for dbDocs trigger
            run_git(repo, "checkout", "--", ".")
            for extra in ("src/helper.py", "src/models.py", "src/user_schema.py", "compose.yml", ".env.sample", "uv.lock", "doc/04-feature-design/helper.md"):
                p = repo / extra
                if p.exists():
                    p.unlink()
            shutil.rmtree(repo / "src" / "billing")
            (repo / "src" / "plain").mkdir()
            run_git(repo, "mv", "src/models/user.py", "src/plain/user.py")
            (repo / "doc" / "04-feature-design" / "user.md").write_text("# User\n\nMoved model module.\n", encoding="utf-8")
            (repo / "doc" / "03-architecture" / "architecture.md").write_text("# Arch\n\nAdded plain package.\n", encoding="utf-8")
            run_git(repo, "add", "doc/04-feature-design/user.md", "doc/03-architecture/architecture.md")
            res_mv = run_cli("check-sync", "--staged", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_mv.returncode, 0)
            self.assertIn("dbDocs", res_mv.stderr)

    def test_anti_bypass_deleted_static_blank_template_skip_git_forged_review_and_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def a(): return 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            (repo / "doc" / "04-feature-design" / "orders.md").write_text("# Orders\n\nOrder workflow blueprint.\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            # Path traversal via --date blocked
            res_trav = run_cli("new", "evil", "--date", "../../../../pwned", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_trav.returncode, 0)
            self.assertFalse((repo.parent / "pwned").exists())

            run_cli("new", "anti-bypass", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "09-changes" / "02-active").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "anti-bypass")

            # Deleting a static doc must not pass
            (repo / "src" / "app.py").write_text("def a(): return 2\n", encoding="utf-8")
            (repo / "doc" / "04-feature-design" / "orders.md").unlink()
            res_del = run_cli("check-sync", "--package", "anti-bypass", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_del.returncode, 0)
            run_git(repo, "checkout", "--", "doc/04-feature-design/orders.md")

            # Blank-line edits & copying untouched template must not pass
            tpl_file = repo / "doc" / "04-feature-design" / "_module-design-template.md"
            with (repo / "doc" / "04-feature-design" / "orders.md").open("a", encoding="utf-8") as fh:
                fh.write("\n   \n")
            shutil.copy2(tpl_file, repo / "doc" / "04-feature-design" / "empty-copy.md")
            res_blank = run_cli("check-sync", "--package", "anti-bypass", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_blank.returncode, 0)
            (repo / "doc" / "04-feature-design" / "empty-copy.md").unlink()

            # --skip-git inside Git repo rejected
            res_skip = run_cli("archive", "anti-bypass", "--skip-git", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_skip.returncode, 0)

            # Forged review marker in feature package rejected
            with (pkg / "04-review.md").open("a", encoding="utf-8") as fh:
                fh.write("\n<!-- godkey-package-type: review -->\n")
            res_forge = run_cli("archive", "anti-bypass", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_forge.returncode, 0)
            self.assertIn("forged", res_forge.stderr)

        # True non-Git dir with ops/*.sql must not deadlock
        with tempfile.TemporaryDirectory() as tmp:
            nongit = Path(tmp)
            run_cli("init", "--profile", "full", "--project-root", str(nongit), cwd=nongit)
            run_cli("new", "non-git-feat", "--state", "active", "--project-root", str(nongit), cwd=nongit)
            pkg = [p for p in (nongit / "doc" / "09-changes" / "02-active").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "non-git-feat")
            (pkg / "ops" / "01_alter.sql").write_text("ALTER TABLE t ADD COLUMN c INT;\n", encoding="utf-8")
            res_ng = run_cli("archive", "non-git-feat", "--project-root", str(nongit), cwd=nongit)
            self.assertEqual(res_ng.returncode, 0, res_ng.stdout + res_ng.stderr)

    def test_waiver_poison_pill_case_and_cheese_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            # Historical hotfix waiver must not poison future commits
            with (repo / "doc" / "09-changes" / "hotfix-log.md").open("a", encoding="utf-8") as fh:
                fh.write("\n<!-- doc-sync-waiver: featureDocs | Single-line null check preserving all public API behavior -->\n")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "fix: old hotfix")

            (repo / "src" / "big_feature.py").write_text("def f(): return 42\n", encoding="utf-8")
            res_no_poison = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_no_poison.returncode, 0)

            # Replacing [TODO with [DONE fails artifact check
            run_cli("new", "cheese-test", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "09-changes" / "02-active").iterdir() if p.is_dir()][0]
            for fname in ("01-plan.md", "02-progress.md", "03-test.md", "04-review.md"):
                p = pkg / fname
                p.write_text(p.read_text(encoding="utf-8").replace("[TODO", "[DONE", 3), encoding="utf-8")
            self.assertNotEqual(run_cli("archive", "cheese-test", "--project-root", str(repo), cwd=repo).returncode, 0)

            # Lazy waiver rejected; lowercase featuredocs + concrete rationale passes
            fill_feature_artifacts(pkg, "cheese-test")
            with (pkg / "02-progress.md").open("a", encoding="utf-8") as fh:
                fh.write("\n<!-- doc-sync-waiver: featureDocs | This change does not need doc updates -->\n")
            res_lazy = run_cli("check-sync", "--package", "cheese-test", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_lazy.returncode, 0)
            self.assertIn("Invalid waiver", res_lazy.stderr)

            prog = (pkg / "02-progress.md").read_text(encoding="utf-8")
            (pkg / "02-progress.md").write_text(
                prog.replace(
                    "<!-- doc-sync-waiver: featureDocs | This change does not need doc updates -->",
                    "<!-- doc-sync-waiver: featuredocs | Internal helper extraction with zero public API or domain changes -->",
                ),
                encoding="utf-8",
            )
            res_ok = run_cli("check-sync", "--package", "cheese-test", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)
            self.assertIn("WAIVED [featureDocs", res_ok.stdout)

    def test_unborn_head_head_fallback_and_same_day_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            run_cli("init", "--profile", "lite", "--project-root", str(repo), cwd=repo)
            run_cli("new", "initial-feat", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "04-changes" / "02-active").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "initial-feat")
            (repo / "app.py").write_text("def start(): return 'ok'\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "feat: initial commit")

            # Untouched init template 02-architecture-and-design.md must fail on root..HEAD
            res_block = run_cli("archive", "initial-feat", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_block.returncode, 0)
            self.assertIn("featureDocs", res_block.stderr)

            # Updating static doc passes archive; same-day duplicate name gets -2
            with (repo / "doc" / "02-architecture-and-design.md").open("a", encoding="utf-8") as fh:
                fh.write("\n### Entrypoint\n- `app.py` exposes `start()` returning ok\n")
            res_ok = run_cli("archive", "initial-feat", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)

            res_new2 = run_cli("new", "initial-feat", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_new2.returncode, 0, res_new2.stderr)
            pkgs2 = [p for p in (repo / "doc" / "04-changes" / "02-active").iterdir() if p.is_dir()]
            self.assertTrue(pkgs2[0].name.endswith("-2"))

        # Clean working tree HEAD~1..HEAD fallback supports both real static doc edit and fresh waiver
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "app.py").write_text("print(1)\n", encoding="utf-8")
            run_cli("init", "--profile", "lite", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            (repo / "app.py").write_text("print(2)\n", encoding="utf-8")
            with (repo / "doc" / "02-architecture-and-design.md").open("a", encoding="utf-8") as fh:
                fh.write("\n### CLI\n- Updated console output behavior\n")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "feat: update app and design")
            res_head_doc = run_cli("check-sync", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_head_doc.returncode, 0, res_head_doc.stdout + res_head_doc.stderr)

            (repo / "app.py").write_text("print(3)\n", encoding="utf-8")
            with (repo / "doc" / "04-changes" / "hotfix-log.md").open("a", encoding="utf-8") as fh:
                fh.write("\n<!-- doc-sync-waiver: featureDocs | Log string wording tweak with zero API or design impact -->\n")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "fix: log wording with waiver")
            res_head_waiver = run_cli("check-sync", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_head_waiver.returncode, 0, res_head_waiver.stdout + res_head_waiver.stderr)
            self.assertIn("WAIVED [featureDocs", res_head_waiver.stdout)

    def test_full_lifecycle_ops_noop_and_standalone_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "order.py").write_text("def create_order():\n    return 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            # Standalone review package works cleanly even with uncommitted code
            (repo / "src" / "order.py").write_text("def create_order():\n    return 99\n", encoding="utf-8")
            res_rev = run_cli("new", "review-order-pr", "--type", "review", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_rev.returncode, 0, res_rev.stderr)
            rev_pkg = [p for p in (repo / "doc" / "09-changes" / "02-active").iterdir() if p.is_dir()][0]
            self.assertFalse((rev_pkg / "01-plan.md").exists())
            (rev_pkg / "04-review.md").write_text(
                "<!-- godkey-package-type: review -->\n# Review: order PR\n\n- Dimension 1 layering clean\n- Dimension 2 magic value 99 at src/order.py:2 should become a named constant\n- Acceptance: replace magic number and re-run tests\n",
                encoding="utf-8",
            )
            res_rev_arch = run_cli("archive", "review-order-pr", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_rev_arch.returncode, 0, res_rev_arch.stdout + res_rev_arch.stderr)

            # Standard package lifecycle + natural English no-op deploy-notes
            run_git(repo, "checkout", "--", "src/order.py")
            run_cli("new", "order-coupons", "--state", "draft", "--project-root", str(repo), cwd=repo)
            self.assertEqual(run_cli("move", "order-coupons", "active", "--project-root", str(repo), cwd=repo).returncode, 0)
            self.assertEqual(
                run_cli("move", "order-coupons", "paused", "--reason", "Waiting on discount rules", "--project-root", str(repo), cwd=repo).returncode,
                0,
            )
            self.assertNotEqual(run_cli("move", "order-coupons", "archive", "--project-root", str(repo), cwd=repo).returncode, 0)
            self.assertEqual(run_cli("move", "order-coupons", "active", "--project-root", str(repo), cwd=repo).returncode, 0)

            active_pkg = [p for p in (repo / "doc" / "09-changes" / "02-active").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(active_pkg, "order-coupons")
            (active_pkg / "ops" / "deploy-notes.md").write_text("# Ops\n\n- No special rollout steps, standard release only\n- No new env vars\n", encoding="utf-8")
            (active_pkg / "ops" / "01_alter_orders.sql").write_text("ALTER TABLE orders ADD COLUMN coupon_id BIGINT;\n", encoding="utf-8")
            (repo / "src" / "order.py").write_text("def create_order(coupon_id=None):\n    return 2 if coupon_id is not None else 1\n", encoding="utf-8")
            (repo / "doc" / "04-feature-design" / "orders.md").write_text("# Orders\n\nAdded optional coupon_id parameter.\n", encoding="utf-8")
            (repo / "doc" / "05-database" / "init_tables.sql").write_text("CREATE TABLE orders (id BIGINT, coupon_id BIGINT);\n", encoding="utf-8")

            res_pass = run_cli("archive", "order-coupons", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_pass.returncode, 0, res_pass.stdout + res_pass.stderr)
            archived_pkg = repo / "doc" / "09-changes" / "99-archive" / active_pkg.name
            self.assertTrue((archived_pkg / "ops" / "01_alter_orders.sql").is_file())

    def test_hotfix_mode_and_git_worktree_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "main-repo"
            repo.mkdir()
            init_git_repo(repo)
            (repo / "app.py").write_text("def run(): return 0\n", encoding="utf-8")
            (repo / "other.py").write_text("def other(): return 1\n", encoding="utf-8")
            run_cli("init", "--profile", "lite", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: init lite")

            (repo / "app.py").write_text("def run(x=None): return 0 if x is None else x\n", encoding="utf-8")
            self.assertNotEqual(run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo).returncode, 0)

            run_cli(
                "hotfix",
                "--title", "Guard None input",
                "--symptom", "Crash on None",
                "--root-cause", "Missing None check",
                "--files", "app.py",
                "--verify", "pytest passed",
                "--project-root", str(repo),
                cwd=repo,
            )
            res_ok = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)

            (repo / "other.py").write_text("def other(): return 2\n", encoding="utf-8")
            res_two = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_two.returncode, 0)
            run_git(repo, "checkout", "--", ".")

            # Worktree hook installation & real git commit enforcement
            wt = Path(tmp) / "wt-branch"
            run_git(repo, "worktree", "add", "-b", "wt-test", str(wt))
            res_hook = run_cli("install-hook", "--project-root", str(wt), cwd=wt)
            self.assertEqual(res_hook.returncode, 0, res_hook.stdout + res_hook.stderr)

            (wt / "app.py").write_text("def run(x=None): return 1 if x is None else x\n", encoding="utf-8")
            run_git(wt, "add", "app.py")
            res_block = run_git(wt, "commit", "-m", "fix: missing log", check=False)
            self.assertNotEqual(res_block.returncode, 0)

            run_cli(
                "hotfix",
                "--title", "Worktree fix",
                "--symptom", "Wrong default",
                "--root-cause", "Off by one",
                "--files", "app.py",
                "--verify", "Verified locally",
                "--project-root", str(wt),
                cwd=wt,
            )
            run_git(wt, "add", "doc/04-changes/hotfix-log.md")
            res_allow = run_git(wt, "commit", "-m", "fix: with hotfix log", check=False)
            self.assertEqual(res_allow.returncode, 0, res_allow.stdout + res_allow.stderr)

    def test_gitignored_changes_dir_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def run(): return 1\n", encoding="utf-8")
            (repo / "src" / "other.py").write_text("def other(): return 2\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            (repo / ".gitignore").write_text("doc/09-changes/\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline with gitignored changes dir")

            # 1) audit shows local-only hint
            res_audit = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_audit.returncode, 0, res_audit.stderr)
            self.assertIn("Detected mode: full", res_audit.stdout)
            self.assertIn("ignored by .gitignore", res_audit.stdout)

            # 2) hotfix mode: missing -> FAIL; wrong file -> FAIL; matching file -> PASS
            (repo / "src" / "app.py").write_text("def run(x=None): return 1 if x is None else x\n", encoding="utf-8")
            self.assertNotEqual(run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo).returncode, 0)

            run_cli(
                "hotfix",
                "--title", "Unrelated fix",
                "--symptom", "Mismatch check",
                "--root-cause", "Recorded other.py only",
                "--files", "src/other.py",
                "--verify", "tests passed",
                "--project-root", str(repo),
                cwd=repo,
            )
            res_hf_wrong = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_hf_wrong.returncode, 0)
            self.assertIn("does not mention modified file", res_hf_wrong.stderr)

            run_cli(
                "hotfix",
                "--title", "Guard None in app",
                "--symptom", "Crash on None",
                "--root-cause", "Missing None guard",
                "--files", "src/app.py",
                "--verify", "tests passed",
                "--project-root", str(repo),
                cwd=repo,
            )
            res_hf_ok = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_hf_ok.returncode, 0, res_hf_ok.stdout + res_hf_ok.stderr)
            self.assertIn("local disk check", res_hf_ok.stdout)

            # 3) pre-commit hook: 2 files -> no-pkg / empty-tpl / 1-char cheese blocked; substantive progress passes
            self.assertEqual(run_cli("install-hook", "--project-root", str(repo), cwd=repo).returncode, 0)
            (repo / "src" / "other.py").write_text("def other(): return 3\n", encoding="utf-8")
            run_git(repo, "add", "src/app.py", "src/other.py")
            self.assertNotEqual(run_git(repo, "commit", "-m", "wip: no pkg", check=False).returncode, 0)

            run_cli("new", "gitignored-feature", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(run_git(repo, "commit", "-m", "wip: empty tpl", check=False).returncode, 0)

            pkg = [p for p in (repo / "doc" / "09-changes" / "02-active").iterdir() if p.is_dir()][0]
            with (pkg / "02-progress.md").open("a", encoding="utf-8") as fh:
                fh.write("\n- x\n")
            self.assertNotEqual(run_git(repo, "commit", "-m", "wip: 1-char cheese", check=False).returncode, 0)

            fill_feature_artifacts(pkg, "gitignored-feature")
            res_wip_ok = run_git(repo, "commit", "-m", "wip: with local progress", check=False)
            self.assertEqual(res_wip_ok.returncode, 0, res_wip_ok.stdout + res_wip_ok.stderr)

            # 4) archive: missing static doc -> FAIL; synced static doc -> PASS without polluting git status
            res_arch_fail = run_cli("archive", "gitignored-feature", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_arch_fail.returncode, 0)
            self.assertIn("featureDocs", res_arch_fail.stderr)

            (repo / "doc" / "04-feature-design" / "core.md").write_text("# Core\n\nUpdated app and other behavior.\n", encoding="utf-8")
            res_arch_ok = run_cli("archive", "gitignored-feature", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_arch_ok.returncode, 0, res_arch_ok.stdout + res_arch_ok.stderr)
            self.assertIn("ARCHIVE PASS", res_arch_ok.stdout)
            self.assertNotIn("09-changes", run_git(repo, "status", "--porcelain").stdout)

        # 5) Partial ignore (only 02-active/ ignored, hotfix-log.md tracked): unmodified tracked hotfix must still block
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def run(): return 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            (repo / ".gitignore").write_text("doc/09-changes/02-active/\n", encoding="utf-8")
            run_cli(
                "hotfix",
                "--title", "Older tracked fix",
                "--symptom", "Old issue",
                "--root-cause", "Old root cause",
                "--files", "src/app.py",
                "--verify", "Old verify",
                "--project-root", str(repo),
                cwd=repo,
            )
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: tracked hotfix + ignored active dir")

            (repo / "src" / "app.py").write_text("def run(): return 2\n", encoding="utf-8")
            res_tracked_block = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_tracked_block.returncode, 0)

    def test_quality_gates_execution_validation_filtering_and_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            cfg_path = repo / "doc" / ".godkey.json"
            base_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

            for label, bad_gates, expect_kw in [
                ("bool timeout", [{"name": "lint", "command": "{python} -c \"pass\"", "timeout": True}], "timeout"),
                ("dup name", [{"name": "dup", "command": ["{python}", "-c", "pass"]}, {"name": "dup", "command": ["{python}", "-c", "pass"]}], "Duplicate"),
                ("unknown key", [{"name": "lint", "command": ["{python}", "-c", "pass"], "timeoutSec": 10}], "unknown field"),
                ("escape cwd", [{"name": "esc", "command": ["{python}", "-c", "pass"], "cwd": ".."}], "traversal"),
                ("abs cwd", [{"name": "abs", "command": ["{python}", "-c", "pass"], "cwd": str(repo)}], "relative"),
            ]:
                cfg_path.write_text(json.dumps({**base_cfg, "qualityGates": bad_gates}, indent=2), encoding="utf-8")
                res_bad = run_cli("audit", "--project-root", str(repo), cwd=repo)
                self.assertNotEqual(res_bad.returncode, 0, label)
                self.assertIn(expect_kw, res_bad.stderr, label)

            cfg_path.write_text(
                json.dumps(
                    {
                        **base_cfg,
                        "qualityGates": [{"name": "nan-t", "command": ["{python}", "-c", "pass"], "timeout": float("nan")}],
                    },
                    allow_nan=True,
                ),
                encoding="utf-8",
            )
            res_nan = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_nan.returncode, 0)
            self.assertIn("timeout", res_nan.stderr)

            good_cfg = {
                **base_cfg,
                "qualityGates": [
                    {
                        "name": "core-check",
                        "command": '"{python}" -c "import pathlib, sys; sys.exit(0 if pathlib.Path(\'gate.ok\').exists() else 1)"',
                        "modes": ["commit", "archive", "strict"],
                    },
                    {
                        "name": "advisory-style",
                        "command": ["{python}", "-c", "import sys; print('style hint'); sys.exit(1)"],
                        "modes": ["commit", "archive"],
                        "required": False,
                    },
                    {
                        "name": "py-glob-check",
                        "command": ["{python}", "-c", "import pathlib; pathlib.Path('py_glob.ran').write_text('1')"],
                        "modes": ["commit", "archive"],
                        "whenChanged": ["**/*.py"],
                    },
                    {
                        "name": "dotdir-only",
                        "command": ["{python}", "-c", "import sys; sys.exit(1)"],
                        "modes": ["commit", "archive"],
                        "whenChanged": [".github/**"],
                    },
                    {
                        "name": "config-only",
                        "command": ["{python}", "-c", "import pathlib; pathlib.Path('cfg.ran').write_text('1')"],
                        "modes": ["commit", "strict"],
                        "whenChanged": ["ruff.toml"],
                    },
                ],
            }
            cfg_path.write_text(json.dumps(good_cfg, indent=2), encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: init with quality gates")

            res_audit = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_audit.returncode, 0, res_audit.stdout + res_audit.stderr)
            self.assertIn("qualityGates (5 enabled)", res_audit.stdout)
            self.assertIn("core-check", res_audit.stdout)

            (repo / "doc" / "04-feature-design" / "notes.md").write_text("# Notes\n\nPure documentation note.\n", encoding="utf-8")
            res_pure_doc = run_cli("check-sync", "--mode", "commit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_pure_doc.returncode, 0, res_pure_doc.stdout + res_pure_doc.stderr)
            self.assertIn("skipped", res_pure_doc.stdout)

            (repo / "gate.ok").write_text("ok\n", encoding="utf-8")
            (repo / "ruff.toml").write_text("line-length = 100\n", encoding="utf-8")
            (repo / "root.py").write_text("R = 1\n", encoding="utf-8")
            (repo / "github").mkdir()
            (repo / "github" / "x.txt").write_text("not dotdir\n", encoding="utf-8")
            res_noncode = run_cli("check-sync", "--mode", "commit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_noncode.returncode, 0, res_noncode.stdout + res_noncode.stderr)
            self.assertTrue((repo / "py_glob.ran").is_file(), "**/*.py should match root.py")
            self.assertTrue((repo / "cfg.ran").is_file(), "ruff.toml should trigger config-only gate")
            self.assertIn("SKIP [dotdir-only]", res_noncode.stdout)
            (repo / "gate.ok").unlink()

            run_cli("new", "quality-gate-feature", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "09-changes" / "02-active").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "quality-gate-feature")
            (repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")

            res_arch_fail = run_cli("archive", "quality-gate-feature", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_arch_fail.returncode, 0)
            self.assertIn("core-check", res_arch_fail.stderr)
            self.assertIn("[advisory]", res_arch_fail.stdout)
            self.assertIn("SKIP [dotdir-only]", res_arch_fail.stdout)

            (repo / "gate.ok").write_text("ok\n", encoding="utf-8")
            res_arch_ok = run_cli("archive", "quality-gate-feature", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_arch_ok.returncode, 0, res_arch_ok.stdout + res_arch_ok.stderr)
            self.assertIn("ARCHIVE PASS", res_arch_ok.stdout)
            self.assertIn("OK [core-check] PASS", res_arch_ok.stdout)

            timeout_cfg = {
                **base_cfg,
                "qualityGates": [
                    {
                        "name": "slow-tree-gate",
                        "command": [
                            "{python}",
                            "-c",
                            "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)']); time.sleep(20)",
                        ],
                        "timeout": 1.0,
                        "modes": ["strict"],
                    },
                ],
            }
            cfg_path.write_text(json.dumps(timeout_cfg, indent=2), encoding="utf-8")
            (repo / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
            res_timeout = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_timeout.returncode, 0)
            self.assertIn("TIMEOUT", res_timeout.stderr)

    def test_scope_limits_warn_block_modules_and_hotfix_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            for mod in ("mod_a", "mod_b"):
                (repo / "src" / mod).mkdir(parents=True)
                (repo / "src" / mod / "a.py").write_text("X = 1\n", encoding="utf-8")
            (repo / "tests").mkdir()
            (repo / "tests" / "test_a.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            cfg_path = repo / "doc" / ".godkey.json"
            base_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

            cfg_path.write_text(
                json.dumps({**base_cfg, "scopeLimits": {"warnFiles": 5, "blockFiles": 2}}, indent=2),
                encoding="utf-8",
            )
            res_bad_lim = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_bad_lim.returncode, 0)
            self.assertIn("blockFiles", res_bad_lim.stderr)

            cfg_path.write_text(
                json.dumps({**base_cfg, "scopeLimits": {"maxFiles": 10}}, indent=2),
                encoding="utf-8",
            )
            res_unk_lim = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_unk_lim.returncode, 0)
            self.assertIn("unknown field", res_unk_lim.stderr)

            cfg_path.write_text(
                json.dumps(
                    {
                        **base_cfg,
                        "scopeLimits": {
                            "warnFiles": 1,
                            "blockFiles": 2,
                            "maxModulesPerPackage": 1,
                            "hotfixMaxFiles": 2,
                            "includeTests": False,
                        },
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: init scope limits")

            (repo / "src" / "mod_a" / "a.py").write_text("X = 2\n", encoding="utf-8")
            (repo / "src" / "mod_b" / "a.py").write_text("X = 2\n", encoding="utf-8")
            (repo / "tests" / "test_a.py").write_text("def test_ok(): assert 2 == 2\n", encoding="utf-8")
            (repo / "doc" / "04-feature-design" / "sync.md").write_text("# Sync\n\nUpdated dual-module behavior.\n", encoding="utf-8")

            res_warn = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_warn.returncode, 0, res_warn.stdout + res_warn.stderr)
            self.assertIn("scopeLimits.warnFiles=1", res_warn.stdout)
            self.assertIn("scopeLimits.maxModulesPerPackage=1", res_warn.stdout)

            run_cli(
                "hotfix",
                "--title", "Two-file hotfix",
                "--symptom", "Null check",
                "--root-cause", "Missing guard",
                "--files", "src/mod_a/a.py, src/mod_b/a.py",
                "--verify", "Verified locally",
                "--project-root", str(repo),
                cwd=repo,
            )
            res_hf = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_hf.returncode, 0, res_hf.stdout + res_hf.stderr)

            (repo / "src" / "mod_a" / "b.py").write_text("Y = 1\n", encoding="utf-8")
            res_block = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_block.returncode, 0)
            self.assertIn("scopeLimits.blockFiles=2", res_block.stderr)

            (repo / "src" / "mod_a" / "b.py").unlink()
            cfg_path.write_text(
                json.dumps(
                    {
                        **base_cfg,
                        "scopeLimits": {"warnFiles": 1, "blockFiles": 2, "hotfixMaxFiles": 2, "includeTests": True},
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            res_inc_test = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_inc_test.returncode, 0)
            self.assertIn("code + test files", res_inc_test.stderr)

    def test_quality_gates_staged_dirty_nongit_and_review_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "a.py").write_text("A = 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            cfg_path = repo / "doc" / ".godkey.json"
            base_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg_path.write_text(
                json.dumps(
                    {
                        **base_cfg,
                        "qualityGates": [
                            {"name": "always-ok-commit", "command": ["{python}", "-c", "pass"], "modes": ["commit"]},
                            {"name": "always-fail-archive", "command": ["{python}", "-c", "import sys; sys.exit(1)"], "modes": ["archive"]},
                        ],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: init")

            (repo / "src" / "a.py").write_text("A = 2\n", encoding="utf-8")
            (repo / "doc" / "04-feature-design" / "a.md").write_text("# A\n\nUpdated A feature spec.\n", encoding="utf-8")
            run_git(repo, "add", "src/a.py", "doc/04-feature-design/a.md")
            (repo / "src" / "a.py").write_text("A = 3\n", encoding="utf-8")
            res_staged = run_cli("check-sync", "--staged", "--mode", "commit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_staged.returncode, 0, res_staged.stdout + res_staged.stderr)
            self.assertIn("Unstaged working tree changes", res_staged.stdout)
            self.assertIn("OK [always-ok-commit] PASS", res_staged.stdout)

            run_cli("new", "review-boundary-check", "--type", "review", "--state", "active", "--project-root", str(repo), cwd=repo)
            rpkg = [p for p in (repo / "doc" / "09-changes" / "02-active").iterdir() if "review-boundary-check" in p.name][0]
            (rpkg / "04-review.md").write_text(
                "<!-- godkey-package-type: review -->\n# Standalone Review Report\n\n## Lens A\nBusiness contracts verified with zero regressions.\n\n## Lens B\nContext-free diff hygiene check passed.\n",
                encoding="utf-8",
            )
            res_rev = run_cli("archive", "review-boundary-check", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_rev.returncode, 0, res_rev.stdout + res_rev.stderr)
            self.assertIn("ARCHIVE PASS", res_rev.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            nongit = Path(tmp)
            run_cli("init", "--profile", "lite", "--project-root", str(nongit), cwd=nongit)
            cfg_path = nongit / "doc" / ".godkey.json"
            base_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg_path.write_text(
                json.dumps(
                    {
                        **base_cfg,
                        "qualityGates": [
                            {"name": "nongit-fail", "command": ["{python}", "-c", "import sys; sys.exit(1)"], "modes": ["strict"]},
                        ],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            res_ng = run_cli("check-sync", "--mode", "strict", "--project-root", str(nongit), cwd=nongit)
            self.assertNotEqual(res_ng.returncode, 0)
            self.assertIn("nongit-fail", res_ng.stderr)

    def test_new_deduplicates_leading_date_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            run_cli("init", "--profile", "lite", "--project-root", str(repo), cwd=repo)

            res1 = run_cli("new", "2026-12-16_dup-date-feature", "--date", "2026-12-16", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res1.returncode, 0, res1.stderr)
            active_dir = repo / "doc" / "04-changes" / "02-active"
            pkg1 = active_dir / "2026-12-16_dup-date-feature"
            self.assertTrue(pkg1.is_dir(), list(active_dir.iterdir()))
            self.assertIn("# Plan: dup-date-feature", (pkg1 / "01-plan.md").read_text(encoding="utf-8"))

            res_dup = run_cli("new", "dup-date-feature", "--date", "2026-12-16", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_dup.returncode, 0)

            res2 = run_cli("new", "2026-12-15_2026-12-16_double-date", "--date", "2026-12-16", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res2.returncode, 0, res2.stderr)
            self.assertTrue((active_dir / "2026-12-16_double-date").is_dir())

            res3 = run_cli("new", "2026-12-16", "--date", "2026-12-16", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res3.returncode, 0, res3.stderr)
            self.assertTrue((active_dir / "2026-12-16_2026-12-16").is_dir())

    def test_archive_closure_gate_blocks_open_defects_and_allows_clean_closure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "calc.py").write_text("def add(a, b): return a + b\n", encoding="utf-8")
            run_cli("init", "--profile", "lite", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            run_cli("new", "closure-gate-test", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "04-changes" / "02-active").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "closure-gate-test")
            (repo / "src" / "calc.py").write_text("def add(a, b): return int(a) + int(b)\n", encoding="utf-8")
            with (repo / "doc" / "02-architecture-and-design.md").open("a", encoding="utf-8") as fh:
                fh.write("\n### Calculator Module\n- `add(a, b)` explicitly coerces integers before summing.\n")

            (pkg / "03-test.md").write_text(
                "# Testing: closure-gate-test\n\n## 2. Test Report\n- Executed `python -m unittest` across nominal and edge cases\n\n### Test Hygiene & Anti-Goodhart Self-Check\n- [x] Verified observable business behavior\n- [ ] All own-implementation defects reproduced during verification are fixed\n",
                encoding="utf-8",
            )
            res_unchk = run_cli("archive", "closure-gate-test", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_unchk.returncode, 0)
            self.assertIn("unchecked checklist", res_unchk.stderr)

            (pkg / "03-test.md").write_text(
                "# Testing: closure-gate-test\n\n## 2. Test Report\n\n### Chain Verification Matrix\n| Chain | Test File | Real Dependency Note | Status |\n|---|---|---|---|\n| Core calc | tests/test_calc.py | Real local execution | FAIL |\n\n### Self-Check\n- [x] All verified\n",
                encoding="utf-8",
            )
            res_tfail = run_cli("archive", "closure-gate-test", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_tfail.returncode, 0)
            self.assertIn("FAIL", res_tfail.stderr)

            (pkg / "03-test.md").write_text(
                "# Testing: closure-gate-test\n<!-- godkey-open-defects: 2 -->\n## Summary\n- Covered nominal and boundary inputs with passing tests\n- [x] All verified\n",
                encoding="utf-8",
            )
            res_tag = run_cli("archive", "closure-gate-test", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_tag.returncode, 0)
            self.assertIn("godkey-open-defects", res_tag.stderr)

            # Clean test report (unchecked checkbox inside fenced code block must NOT false-trigger)
            (pkg / "03-test.md").write_text(
                "# Testing: closure-gate-test\n\n## 2. Test Report\n\n### Chain Verification Matrix\n| Chain | Test File | Real Dependency Note | Status |\n|---|---|---|---|\n| Core calc | tests/test_calc.py | Real local execution | PASS |\n\n```markdown\n- [ ] Fenced example checkbox must be ignored\n```\n\n### Self-Check\n- [x] All own-implementation defects fixed and re-verified\n",
                encoding="utf-8",
            )

            (pkg / "04-review.md").write_text(
                "# Review: closure-gate-test\n\n## 2. Residual Risks\n- **Overall verdict**: BLOCK pending fixes\n- **Open P0 / P1 count**: P0 = 0, P1 = 0\n\n### Acceptance Checklist\n- [x] Lens A & B completed\n",
                encoding="utf-8",
            )
            res_blk = run_cli("archive", "closure-gate-test", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_blk.returncode, 0)
            self.assertIn("overall review verdict", res_blk.stderr)

            (pkg / "04-review.md").write_text(
                "# Review: closure-gate-test\n\n## 2. Residual Risks\n- **Overall verdict**: PASS\n- **Open P0 / P1 count**: P0 = 0, P1 = 2\n\n### Acceptance Checklist\n- [x] Lens A & B completed\n",
                encoding="utf-8",
            )
            res_p1 = run_cli("archive", "closure-gate-test", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_p1.returncode, 0)
            self.assertIn("P1=2", res_p1.stderr)

            (pkg / "04-review.md").write_text(
                "# Review: closure-gate-test\n\n## 2. Residual Risks\n- **Overall verdict**: PASS\n- **Open P0 / P1 count**: P0 = 0, P1 = 0\n\n## 3. Issue List\n### P1 High Priority\n- src/calc.py:1 missing type validation | Re-check status: OPEN\n\n### Acceptance Checklist\n- [x] Lens A & B completed\n",
                encoding="utf-8",
            )
            res_open_item = run_cli("archive", "closure-gate-test", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_open_item.returncode, 0)
            self.assertIn("P0/P1 list item", res_open_item.stderr)

            (pkg / "04-review.md").write_text(
                "# Review: closure-gate-test\n\n## 2. Residual Risks\n- **Overall verdict**: Round 1 BLOCK -> Re-check PASS\n- **P0 / P1 / P2 / P3 count**: P0 = 0, P1 = 1 (all resolved), P2 = 0, P3 = 0\n\n## 3. Issue List\n### P1 High Priority\n- src/calc.py:1 missing type validation | Re-check status: OPEN -> Fixed PASS\n\n### Acceptance Checklist\n- [x] All Lens A/B and verification defects cleared\n",
                encoding="utf-8",
            )
            res_pass = run_cli("archive", "closure-gate-test", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_pass.returncode, 0, res_pass.stdout + res_pass.stderr)
            self.assertIn("ARCHIVE PASS", res_pass.stdout)

            # Standalone review package (--type review) MUST be allowed to archive with BLOCK & open findings
            run_cli("new", "review-baseline-audit", "--type", "review", "--state", "active", "--project-root", str(repo), cwd=repo)
            rpkg = [p for p in (repo / "doc" / "04-changes" / "02-active").iterdir() if "review-baseline-audit" in p.name][0]
            (rpkg / "04-review.md").write_text(
                "<!-- godkey-package-type: review -->\n# Review: baseline-audit\n\n## 2. Residual Risks\n- **Overall verdict**: BLOCK pending future fix package\n- **Open P0 / P1 count**: P0 = 1, P1 = 3\n\n### P0 Blocker\n- src/calc.py:1 critical overflow bug | Re-check status: OPEN\n\n### Acceptance Checklist\n- [ ] Pending follow-up feature package\n",
                encoding="utf-8",
            )
            res_rev = run_cli("archive", "review-baseline-audit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_rev.returncode, 0, res_rev.stdout + res_rev.stderr)
            self.assertIn("ARCHIVE PASS", res_rev.stdout)

    def test_archive_closure_adversarial_templates_tables_verdicts_and_redos(self) -> None:
        import time

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "auth.py").write_text("def check(): return True\n", encoding="utf-8")
            run_cli("init", "--profile", "lite", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            run_cli("new", "adversarial-closure", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "04-changes" / "02-active").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "adversarial-closure")
            (repo / "src" / "auth.py").write_text("def check(tok): return bool(tok)\n", encoding="utf-8")
            with (repo / "doc" / "02-architecture-and-design.md").open("a", encoding="utf-8") as fh:
                fh.write("\n### Auth Module\n- `check(tok)` validates non-empty tokens.\n")

            (pkg / "03-test.md").write_text(
                "# Testing: adversarial-closure\n\n"
                "## 1. Test Plan (Testing Workflow Pass 0-1)\n\n"
                "### Key Test Cases\n"
                "| ID | Scenario | Input / Action | Expected Result | Priority |\n"
                "|---|---|---|---|---|\n"
                "| TC-03 | Error path | Empty token | Error 400 returned | P1 |\n"
                "| TC-04 | Bad format | Invalid sig | FAIL (blocked) | P1 |\n\n"
                "## 2. Test Report (Testing Workflow Pass 5)\n\n"
                "### Chain Verification Matrix\n"
                "| Chain | Test File | Command (escaped \\| pipe) | Status |\n"
                "|---|---|---|---|\n"
                "| Auth chain | tests/test_auth.py | `echo a \\| pytest` | ❌ FAIL -> ✅ PASS |\n\n"
                "### Test Hygiene & Anti-Goodhart Self-Check\n"
                "- [x] All checks and reproduced own defects cleared\n",
                encoding="utf-8",
            )
            (pkg / "04-review.md").write_text(
                "# Review: adversarial-closure\n\n"
                "## 2. Residual Risks\n"
                "- **Overall verdict**: PASS (no failed checks, zero blocked items)\n"
                "- **Open P0 / P1 count**: P0 = 1 -> 0, P1 = 2 -> 0\n\n"
                "## 3. Issue List\n"
                "### P1 High Priority\n"
                "- api.py:20 fixed handling when upstream returns status: failed | Re-check status: Fixed PASS\n\n"
                "### Acceptance Checklist\n"
                "- [x] All cleared\n",
                encoding="utf-8",
            )
            clean_test = (pkg / "03-test.md").read_text(encoding="utf-8")
            clean_review = (pkg / "04-review.md").read_text(encoding="utf-8")

            for body in (
                "# Testing\n\n## 2. Test Report\n| Chain | Status |\n|---|---|\n| A | [FAIL] |\n- [x] ok\n",
                "# Testing\n\n## 2. Test Report\n| Chain | Status |\n|---|---|\n| B | 🔴 FAIL |\n- [x] ok\n",
                "# Testing\n\n## 2. Test Report\n| Chain | Status |\n|---|---|\n| C | 2 passed, 1 failed |\n- [x] ok\n",
            ):
                (pkg / "03-test.md").write_text(body, encoding="utf-8")
                res = run_cli("archive", "adversarial-closure", "--project-root", str(repo), cwd=repo)
                self.assertNotEqual(res.returncode, 0, body)
            (pkg / "03-test.md").write_text(clean_test, encoding="utf-8")

            for body in (
                "# Review\n## 2. Residual Risks\n- **Overall verdict**: PASS\n## 3. Issue List\n### P1 High Priority\n| Lens | File | Description | Status |\n|---|---|---|---|\n| B | api.py:10 | Incorrect status code returned | OPEN |\n- [x] ok\n",
                "# Review\n## 2. Residual Risks\n- **Overall verdict**: PASS\n## 3. Issue List\n### P1 High Priority\n#### P1-1 Auth bypass\n- **Status**: OPEN (waiting for fix)\n- [x] ok\n",
                "# Review\n## 2. Residual Risks\n- **Overall verdict**: PASS\n## 3. Issue List\n### P0 Blocker\n- parser.py:88 | Status: OPEN | Suggest changing fn() -> Result\n- [x] ok\n",
                "# Review\n## 2. Residual Risks\n- **Overall verdict**: BLOCK pending fixes (zero unresolved P0, 1 open P1)\n- [x] ok\n",
                "# Review\n## 2. Residual Risks\n- **Overall verdict**: PASS\n- **P0 / P1 count**: P0 = 1 (all fixed), P1 = 1 (OPEN)\n- [x] ok\n",
                "# Review\n## 2. Residual Risks\n- **Overall verdict**: PASS\n- **P0 / P1 count**: P0 = 0, P1 = 10 (all resolved? no, 10 open)\n- [x] ok\n",
                "# Review\n## 2. Residual Risks\n- **Overall verdict**: PASS\n## 3. Issue List\n### P1 High Priority\n- src/auth.py:12 missing refresh check | Re-check status: BLOCKED (deferred)\n- [x] ok\n",
                "# Review\n## 2. Residual Risks\n- **Overall verdict**: PASS\n## 3. Issue List\n### P1 High Priority\n- src/auth.py:12 missing refresh check | 复检状态：遗留待修（下版本处理）\n- [x] ok\n",
                "# Review\n## 2. Residual Risks\n- **Overall verdict**: PASS\n## 3. Issue List\n### P0 Blocker\n- src/auth.py:18 privilege escalation | 复检状态：阻塞（待确认）\n- [x] ok\n",
            ):
                (pkg / "04-review.md").write_text(body, encoding="utf-8")
                res = run_cli("archive", "adversarial-closure", "--project-root", str(repo), cwd=repo)
                self.assertNotEqual(res.returncode, 0, body)

            (pkg / "04-review.md").write_text(
                clean_review + "\n### P1 High Priority\n- src/auth.py:2 status:" + (" " * 5000) + "PASS\n",
                encoding="utf-8",
            )
            t0 = time.monotonic()
            res_ok = run_cli("archive", "adversarial-closure", "--project-root", str(repo), cwd=repo)
            elapsed = time.monotonic() - t0
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)
            self.assertIn("ARCHIVE PASS", res_ok.stdout)
            self.assertLess(elapsed, 5.0, f"suspected ReDoS: elapsed={elapsed:.2f}s")


if __name__ == "__main__":
    unittest.main()
