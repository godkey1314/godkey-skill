#!/usr/bin/env python3
"""GodKey Gate 真实链路集成与边界回归测试（真实临时 Git 仓库 + 真实 CLI / Git Hook 调用）。"""

from __future__ import annotations

import json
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


def fill_feature_artifacts(pkg: Path, feature_title: str = "测试功能") -> None:
    (pkg / "01-方案.md").write_text(
        f"# 方案：{feature_title}\n\n## 背景\n- 实现{feature_title}并保持分层清晰\n- 涉及核心业务模块与对应单元测试\n- 验收标准为真实链路全部通过\n",
        encoding="utf-8",
    )
    prog_path = pkg / "02-进展.md"
    base_line = ""
    if prog_path.is_file():
        for ln in prog_path.read_text(encoding="utf-8").splitlines():
            if "godkey-base-commit:" in ln:
                base_line = ln
                break
    prog_path.write_text(
        f"# 进展：{feature_title}\n\n{base_line}\n\n"
        f"## 变更前快照\n- 原实现未支持 {feature_title}\n\n"
        f"## 迭代记录\n- 完成 {feature_title} 核心代码实现与本地联调验证\n- 已核对上下游调用方并清理废弃代码\n\n"
        f"## 静态文档同步记录\n- 已同步功能设计与相关静态快照\n",
        encoding="utf-8",
    )
    (pkg / "03-测试.md").write_text(
        f"# 测试：{feature_title}\n\n## 结果\n- 运行单元测试与真实链路测试覆盖正常、空值与异常路径\n- 执行结果：全部用例通过无跳过\n",
        encoding="utf-8",
    )
    (pkg / "04-审查.md").write_text(
        f"# 审查：{feature_title}\n\n## 结论\n- 架构合规与代码质量五维度逐项核查完毕，零跨层污染\n- 模式扩散已扫同目录全部文件，无同类值语义或并发缺陷\n",
        encoding="utf-8",
    )


class TestGodKeyGate(unittest.TestCase):
    def test_audit_discovery_and_fresh_template_accuracy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1) 空目录 -> uninitialized
            res = run_cli("audit", "--project-root", str(root), cwd=root)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("识别模式：uninitialized", res.stdout)

            # 2) GitHub/Gitee 新建空仓库（仅有极简 README + .gitignore，无源码）仍应判定 uninitialized
            (root / "README.md").write_text("# My New Repo\n", encoding="utf-8")
            (root / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
            res_empty_gh = run_cli("audit", "--project-root", str(root), cwd=root)
            self.assertIn("识别模式：uninitialized", res_empty_gh.stdout)

            # 3) 嵌套源码目录（无顶层 README 标志构建文件）应判定 external
            (root / "services" / "order").mkdir(parents=True)
            (root / "services" / "order" / "main.py").write_text("print('order')\n", encoding="utf-8")
            res_ext = run_cli("audit", "--project-root", str(root), cwd=root)
            self.assertIn("识别模式：external", res_ext.stdout)

        # 4) 刚 init 完一字未填的 full / lite 模板不得误报“✅ 有内容”
        with tempfile.TemporaryDirectory() as tmp:
            full_repo = Path(tmp) / "full"
            full_repo.mkdir()
            run_cli("init", "--profile", "full", "--project-root", str(full_repo), cwd=full_repo)
            res_full = run_cli("audit", "--project-root", str(full_repo), cwd=full_repo)
            self.assertEqual(res_full.returncode, 0)
            self.assertNotIn("✅ 有内容", res_full.stdout)
            self.assertIn("ℹ️ 默认通用规范（未定制）", res_full.stdout)

            lite_repo = Path(tmp) / "lite"
            lite_repo.mkdir()
            run_cli("init", "--profile", "lite", "--project-root", str(lite_repo), cwd=lite_repo)
            res_lite = run_cli("audit", "--project-root", str(lite_repo), cwd=lite_repo)
            self.assertEqual(res_lite.returncode, 0)
            self.assertNotIn("✅ 有内容", res_lite.stdout)
            self.assertIn("02-架构与设计.md", res_lite.stdout)
            self.assertIn("⚠️ 仅模板占位", res_lite.stdout)

            # 5) 多模块 *_doc 提示 + 非法配置优雅报错（无 Traceback）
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
            res_bad_json = run_cli("audit", "--doc-root", "backend_doc", "--project-root", str(multi), cwd=multi)
            self.assertNotEqual(res_bad_json.returncode, 0)
            self.assertNotIn("Traceback", res_bad_json.stderr)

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

            # 1) 同目录新增普通文件 src/helper.py 不应误报 archDocs
            run_cli("new", "工具函数", "--state", "active", "--project-root", str(repo), cwd=repo)
            (repo / "src" / "helper.py").write_text("def fmt(v): return str(v)\n", encoding="utf-8")
            (repo / "doc" / "04-功能设计" / "helper.md").write_text("# Helper\n\n提供字符串格式化工具。\n", encoding="utf-8")
            res_ok = run_cli("check-sync", "--package", "工具函数", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)

            # 2) 新增顶层子模块目录 src/billing/invoice.py 必须触发 archDocs
            (repo / "src" / "billing").mkdir()
            (repo / "src" / "billing" / "invoice.py").write_text("def bill(): return 1\n", encoding="utf-8")
            res_arch = run_cli("check-sync", "--package", "工具函数", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_arch.returncode, 0)
            self.assertIn("archDocs", res_arch.stderr)

            # 3) 常见 DB/运维文件名（models.py / user_schema.py / docker-compose.yml / Dockerfile.prod / nginx.conf / deploy.yaml）全部必须命中
            (repo / "src" / "models.py").write_text("class Order: pass\n", encoding="utf-8")
            (repo / "src" / "user_schema.py").write_text("class S: pass\n", encoding="utf-8")
            (repo / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
            (repo / "Dockerfile.prod").write_text("FROM python:3.12\n", encoding="utf-8")
            (repo / "nginx.conf").write_text("events {}\n", encoding="utf-8")
            (repo / "deploy.yaml").write_text("kind: Deployment\n", encoding="utf-8")
            res_hints = run_cli("check-sync", "--package", "工具函数", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_hints.returncode, 0)
            self.assertIn("dbDocs", res_hints.stderr)
            self.assertIn("opsDocs", res_hints.stderr)

            # 4) git mv 把 src/models/user.py 改名为 src/plain/user.py 仍应命中 dbDocs（保留旧路径）
            run_git(repo, "checkout", "--", ".")
            for extra in ("src/helper.py", "src/models.py", "src/user_schema.py", "docker-compose.yml", "Dockerfile.prod", "nginx.conf", "deploy.yaml", "doc/04-功能设计/helper.md"):
                p = repo / extra
                if p.exists():
                    p.unlink()
            if (repo / "src" / "billing").exists():
                import shutil
                shutil.rmtree(repo / "src" / "billing")
            (repo / "src" / "plain").mkdir()
            run_git(repo, "mv", "src/models/user.py", "src/plain/user.py")
            (repo / "doc" / "04-功能设计" / "user.md").write_text("# User\n\n调整模型位置。\n", encoding="utf-8")
            (repo / "doc" / "03-系统架构" / "架构设计.md").write_text("# 架构\n\n新增 plain 目录。\n", encoding="utf-8")
            run_git(repo, "add", "doc/04-功能设计/user.md", "doc/03-系统架构/架构设计.md")
            res_mv = run_cli("check-sync", "--staged", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_mv.returncode, 0)
            self.assertIn("dbDocs", res_mv.stderr)

    def test_anti_bypass_deleted_static_blank_line_skip_git_and_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def a(): return 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            (repo / "doc" / "04-功能设计" / "订单.md").write_text("# 订单模块\n\n下单逻辑说明。\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            # 1) --date 路径穿越必须被拒绝
            res_trav = run_cli("new", "evil", "--date", "../../../../pwned", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_trav.returncode, 0)
            self.assertFalse((repo.parent / "pwned").exists())

            run_cli("new", "防绕过测试", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "09-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "防绕过测试")

            # 2) 改代码 + 删除静态文档 -> 必须 FAIL
            (repo / "src" / "app.py").write_text("def a(): return 2\n", encoding="utf-8")
            (repo / "doc" / "04-功能设计" / "订单.md").unlink()
            res_del = run_cli("check-sync", "--package", "防绕过测试", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_del.returncode, 0)
            self.assertIn("featureDocs", res_del.stderr)
            run_git(repo, "checkout", "--", "doc/04-功能设计/订单.md")

            # 3) 仅改 _模块设计模板.md 或给真实文档加空行 -> 必须 FAIL
            tpl_file = repo / "doc" / "04-功能设计" / "_模块设计模板.md"
            with tpl_file.open("a", encoding="utf-8") as fh:
                fh.write("\n")
            with (repo / "doc" / "04-功能设计" / "订单.md").open("a", encoding="utf-8") as fh:
                fh.write("\n   \n")
            res_blank = run_cli("check-sync", "--package", "防绕过测试", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_blank.returncode, 0)
            self.assertIn("featureDocs", res_blank.stderr)

            # 4) 真实 Git 仓库中 --skip-git 必须被拒绝
            res_skip = run_cli("archive", "防绕过测试", "--skip-git", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_skip.returncode, 0)
            self.assertIn("禁止使用 `--skip-git`", res_skip.stderr)

            # 5) 原封不动复制 _模块设计模板.md 为新静态文件 -> 必须 FAIL
            import shutil
            shutil.copy2(tpl_file, repo / "doc" / "04-功能设计" / "空复制模块.md")
            res_copy_tpl = run_cli("check-sync", "--package", "防绕过测试", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_copy_tpl.returncode, 0)
            self.assertIn("featureDocs", res_copy_tpl.stderr)
            (repo / "doc" / "04-功能设计" / "空复制模块.md").unlink()

            # 6) 普通功能包在 04-审查.md 中伪造 review 标记 -> 必须被拒绝，不能绕过门禁
            with (pkg / "04-审查.md").open("a", encoding="utf-8") as fh:
                fh.write("\n<!-- godkey-package-type: review -->\n")
            res_forge = run_cli("archive", "防绕过测试", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_forge.returncode, 0)
            self.assertIn("禁止伪造独立审查包", res_forge.stderr)

        # 5) 真正的非 Git 目录含 ops/*.sql 不应死锁
        with tempfile.TemporaryDirectory() as tmp:
            nongit = Path(tmp)
            run_cli("init", "--profile", "full", "--project-root", str(nongit), cwd=nongit)
            run_cli("new", "非Git功能", "--state", "active", "--project-root", str(nongit), cwd=nongit)
            pkg = [p for p in (nongit / "doc" / "09-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "非Git功能")
            (pkg / "ops" / "01_alter.sql").write_text("ALTER TABLE t ADD COLUMN c INT;\n", encoding="utf-8")
            res_ng = run_cli("archive", "非Git功能", "--project-root", str(nongit), cwd=nongit)
            self.assertEqual(res_ng.returncode, 0, res_ng.stdout + res_ng.stderr)
            self.assertIn("ARCHIVE PASS", res_ng.stdout)

    def test_waiver_poison_pill_case_and_cheese_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            # 1) 在历史 hotfix记录.md 写过一次豁免并提交 -> 绝不能永久豁免未来无关改动
            with (repo / "doc" / "09-迭代变更" / "hotfix记录.md").open("a", encoding="utf-8") as fh:
                fh.write("\n<!-- doc-sync-waiver: featureDocs | 纯单行空值防护不改变任何接口与业务规则 -->\n")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "fix: old hotfix with waiver")

            (repo / "src" / "big_feature.py").write_text("def f(): return 42\n", encoding="utf-8")
            res_no_poison = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_no_poison.returncode, 0)
            self.assertIn("featureDocs", res_no_poison.stderr)

            # 2) 敷衍模板替换（把 [待填写 改成 [已看）必须被产物检查拦截
            run_cli("new", "敷衍测试", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "09-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            for fname in ("01-方案.md", "02-进展.md", "03-测试.md", "04-审查.md"):
                p = pkg / fname
                p.write_text(p.read_text(encoding="utf-8").replace("[待填写", "[已看", 3), encoding="utf-8")
            res_cheese = run_cli("archive", "敷衍测试", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_cheese.returncode, 0)

            # 3) 敷衍 11 字套话 & 重复字符豁免被拦截；小写键 featuredocs + 含“具体原因”的正当理由正常生效
            fill_feature_artifacts(pkg, "敷衍测试")
            with (pkg / "02-进展.md").open("a", encoding="utf-8") as fh:
                fh.write("\n<!-- doc-sync-waiver: featureDocs | 本次改动不需要更新文档 -->\n")
            res_lazy = run_cli("check-sync", "--package", "敷衍测试", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_lazy.returncode, 0)
            self.assertIn("无效豁免声明", res_lazy.stderr)

            prog = (pkg / "02-进展.md").read_text(encoding="utf-8")
            (pkg / "02-进展.md").write_text(
                prog.replace(
                    "<!-- doc-sync-waiver: featureDocs | 本次改动不需要更新文档 -->",
                    "<!-- doc-sync-waiver: featuredocs | 具体原因在于仅内部辅助拆分，对外接口契约未变 -->",
                ),
                encoding="utf-8",
            )
            res_case_ok = run_cli("check-sync", "--package", "敷衍测试", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_case_ok.returncode, 0, res_case_ok.stdout + res_case_ok.stderr)
            self.assertIn("WAIVED [featureDocs", res_case_ok.stdout)

    def test_unborn_head_first_commit_and_same_day_archive_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            run_cli("init", "--profile", "lite", "--project-root", str(repo), cwd=repo)
            # 无任何 commit（unborn HEAD）时建包 -> 写源码 -> 做首次提交 -> archive 必须检查 root..HEAD
            run_cli("new", "首版功能", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "04-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "首版功能")
            (repo / "app.py").write_text("def start(): return 'ok'\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "feat: initial commit without updating design doc")

            # 1) 未更新 02-架构与设计.md（原样 init 模板未填实质内容）在 unborn HEAD 首提交下也必须拦截！
            res_unborn_untouched = run_cli("archive", "首版功能", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_unborn_untouched.returncode, 0)
            self.assertIn("featureDocs", res_unborn_untouched.stderr)

            # 真实更新 02-架构与设计.md 后归档成功
            with (repo / "doc" / "02-架构与设计.md").open("a", encoding="utf-8") as fh:
                fh.write("\n### 启动模块\n- `app.py` 提供 `start()` 入口返回健康状态\n")
            res_first = run_cli("archive", "首版功能", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_first.returncode, 0, res_first.stdout + res_first.stderr)

            # 同日再建同名包 -> 自动递增 -2 且可正常归档
            res_new2 = run_cli("new", "首版功能", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_new2.returncode, 0, res_new2.stderr)
            pkgs2 = [p for p in (repo / "doc" / "04-迭代变更" / "02-进行中").iterdir() if p.is_dir()]
            self.assertEqual(len(pkgs2), 1)
            self.assertTrue(pkgs2[0].name.endswith("-2"))

        # 2) 验证干净工作区回退 HEAD~1..HEAD：真实静态文档修改 & 新提交合法豁免均正常生效
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "app.py").write_text("print(1)\n", encoding="utf-8")
            run_cli("init", "--profile", "lite", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline")

            # Commit 1: 同时真实修改 app.py 和 02-架构与设计.md -> 工作区干净时 HEAD~1..HEAD 必须 PASS
            (repo / "app.py").write_text("print(2)\n", encoding="utf-8")
            with (repo / "doc" / "02-架构与设计.md").open("a", encoding="utf-8") as fh:
                fh.write("\n### 主入口模块\n- 新增命令行输出行为说明\n")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "feat: update app and design")
            res_head_doc = run_cli("check-sync", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_head_doc.returncode, 0, res_head_doc.stdout + res_head_doc.stderr)

            # Commit 2: 同时修改 app.py 并在 hotfix记录.md 追加新豁免 -> 工作区干净时 HEAD~1..HEAD 必须读到新豁免并 WAIVED PASS
            (repo / "app.py").write_text("print(3)\n", encoding="utf-8")
            with (repo / "doc" / "04-迭代变更" / "hotfix记录.md").open("a", encoding="utf-8") as fh:
                fh.write("\n<!-- doc-sync-waiver: featureDocs | 纯日志文本微调不改变对外接口与业务规则 -->\n")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "fix: log tweak with waiver")
            res_head_waiver = run_cli("check-sync", "--mode", "archive", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_head_waiver.returncode, 0, res_head_waiver.stdout + res_head_waiver.stderr)
            self.assertIn("WAIVED [featureDocs", res_head_waiver.stdout)

    def test_full_lifecycle_ops_noop_and_standalone_review_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "order.py").write_text("def create_order():\n    return 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: initial baseline")

            # 1) 独立审查包（--type review）：工作区有未提交代码改动时仍可干净建包并归档
            (repo / "src" / "order.py").write_text("def create_order():\n    return 99\n", encoding="utf-8")
            res_rev_new = run_cli("new", "审查_订单PR", "--type", "review", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_rev_new.returncode, 0, res_rev_new.stderr)
            rev_pkg = [p for p in (repo / "doc" / "09-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            self.assertFalse((rev_pkg / "01-方案.md").exists())
            with (rev_pkg / "04-审查.md").open("a", encoding="utf-8") as fh:
                fh.write("\n## 实审结论\n- 位置 src/order.py:1 存在硬编码魔法值 99，建议抽取常量\n- 其余五维度均核查完毕，验收标准见上文\n")
            # 去掉模板剩余 [待填写] 以便通过实质检查
            (rev_pkg / "04-审查.md").write_text(
                "<!-- godkey-package-type: review -->\n# 审查：订单PR\n\n- 维度1架构合规：分层清晰无越界\n- 维度2代码质量：src/order.py:1 存在硬编码魔法值 99，建议改具名常量\n- 验收标准：清理魔法值并跑通回归测试\n",
                encoding="utf-8",
            )
            res_rev_arch = run_cli("archive", "审查_订单PR", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_rev_arch.returncode, 0, res_rev_arch.stdout + res_rev_arch.stderr)
            self.assertIn("ARCHIVE PASS", res_rev_arch.stdout)

            # 2) 标准功能包：draft -> active -> paused -> active -> archive，且 deploy-notes 写“无特殊上线步骤”不误报 opsDocs
            run_git(repo, "checkout", "--", "src/order.py")
            run_cli("new", "订单加优惠券", "--state", "draft", "--project-root", str(repo), cwd=repo)
            self.assertEqual(run_cli("move", "订单加优惠券", "active", "--project-root", str(repo), cwd=repo).returncode, 0)
            self.assertEqual(
                run_cli("move", "订单加优惠券", "paused", "--reason", "等产品确认满减规则", "--project-root", str(repo), cwd=repo).returncode,
                0,
            )
            self.assertNotEqual(run_cli("move", "订单加优惠券", "archive", "--project-root", str(repo), cwd=repo).returncode, 0)
            self.assertNotEqual(run_cli("archive", "订单加优惠券", "--project-root", str(repo), cwd=repo).returncode, 0)
            self.assertEqual(run_cli("move", "订单加优惠券", "active", "--project-root", str(repo), cwd=repo).returncode, 0)

            active_pkg = [p for p in (repo / "doc" / "09-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(active_pkg, "订单加优惠券")
            (active_pkg / "ops" / "deploy-notes.md").write_text("# 运维\n\n- 无特殊上线步骤，常规发布即可\n- 本次无新增环境变量\n", encoding="utf-8")
            (active_pkg / "ops" / "01_alter_orders.sql").write_text("ALTER TABLE orders ADD COLUMN coupon_id BIGINT;\n", encoding="utf-8")
            (repo / "src" / "order.py").write_text("def create_order(coupon_id=None):\n    return 2 if coupon_id is not None else 1\n", encoding="utf-8")
            (repo / "doc" / "04-功能设计" / "订单.md").write_text("# 订单模块\n\n支持 coupon_id 入参。\n", encoding="utf-8")
            (repo / "doc" / "05-数据库" / "init_tables.sql").write_text("CREATE TABLE orders (id BIGINT, coupon_id BIGINT);\n", encoding="utf-8")

            res_pass = run_cli("archive", "订单加优惠券", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_pass.returncode, 0, res_pass.stdout + res_pass.stderr)
            archived_pkg = repo / "doc" / "09-迭代变更" / "99-已归档" / active_pkg.name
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

            # 1) hotfix 专用模式：单文件未记台账 -> FAIL；记台账 -> PASS；改 2 个文件 -> FAIL
            (repo / "app.py").write_text("def run(x=None): return 0 if x is None else x\n", encoding="utf-8")
            res_hf_missing = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_hf_missing.returncode, 0)

            run_cli(
                "hotfix",
                "--title", "修复空值",
                "--symptom", "None 入参报错",
                "--root-cause", "未判空",
                "--files", "app.py",
                "--verify", "pytest 通过",
                "--project-root", str(repo),
                cwd=repo,
            )
            res_hf_ok = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_hf_ok.returncode, 0, res_hf_ok.stdout + res_hf_ok.stderr)

            (repo / "other.py").write_text("def other(): return 2\n", encoding="utf-8")
            res_hf_two = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_hf_two.returncode, 0)
            self.assertIn("超出单文件小修上限", res_hf_two.stderr)
            run_git(repo, "checkout", "--", ".")

            # 2) Git Worktree 安装 pre-commit hook 并实测真实 git commit 拦截与放行
            wt = Path(tmp) / "wt-branch"
            run_git(repo, "worktree", "add", "-b", "wt-test", str(wt))
            res_wt_hook = run_cli("install-hook", "--project-root", str(wt), cwd=wt)
            self.assertEqual(res_wt_hook.returncode, 0, res_wt_hook.stdout + res_wt_hook.stderr)

            (wt / "app.py").write_text("def run(x=None): return 1 if x is None else x\n", encoding="utf-8")
            run_git(wt, "add", "app.py")
            res_block = run_git(wt, "commit", "-m", "fix: missing doc", check=False)
            self.assertNotEqual(res_block.returncode, 0, "worktree 中 pre-commit hook 应拦截无记录代码提交")

            run_cli(
                "hotfix",
                "--title", "worktree小修",
                "--symptom", "返回值偏差",
                "--root-cause", "默认值写错",
                "--files", "app.py",
                "--verify", "手工验证通过",
                "--project-root", str(wt),
                cwd=wt,
            )
            run_git(wt, "add", "doc/04-迭代变更/hotfix记录.md")
            res_allow = run_git(wt, "commit", "-m", "fix: with hotfix log", check=False)
            self.assertEqual(res_allow.returncode, 0, res_allow.stdout + res_allow.stderr)

            # 3) 拒绝覆盖已有非 godkey 自定义 hook
            hook_path = Path(run_git(wt, "rev-parse", "--git-path", "hooks/pre-commit").stdout.strip())
            if not hook_path.is_absolute():
                hook_path = (wt / hook_path).resolve()
            hook_path.write_text("#!/bin/sh\necho custom\n", encoding="utf-8")
            res_no_clobber = run_cli("install-hook", "--project-root", str(wt), cwd=wt)
            self.assertNotEqual(res_no_clobber.returncode, 0)

    def test_gitignored_changes_dir_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def run(): return 1\n", encoding="utf-8")
            (repo / "src" / "other.py").write_text("def other(): return 2\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            (repo / ".gitignore").write_text("doc/09-迭代变更/\n", encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: baseline with gitignored changes dir")

            # 1) audit 显式标注本地保留且正常工作
            res_audit = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_audit.returncode, 0, res_audit.stderr)
            self.assertIn("识别模式：full", res_audit.stdout)
            self.assertIn("已被 .gitignore 忽略", res_audit.stdout)

            # 2) hotfix 模式：未记台账 -> FAIL；记错文件名 -> FAIL；记对文件名 -> PASS
            (repo / "src" / "app.py").write_text("def run(x=None): return 1 if x is None else x\n", encoding="utf-8")
            self.assertNotEqual(run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo).returncode, 0)

            run_cli(
                "hotfix",
                "--title", "无关文件记录",
                "--symptom", "测试不匹配拦截",
                "--root-cause", "仅记录了 other.py",
                "--files", "src/other.py",
                "--verify", "单测通过",
                "--project-root", str(repo),
                cwd=repo,
            )
            res_hf_wrong = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_hf_wrong.returncode, 0)
            self.assertIn("未涵盖本次改动文件", res_hf_wrong.stderr)

            run_cli(
                "hotfix",
                "--title", "修复 app 空值",
                "--symptom", "None 入参未处理",
                "--root-cause", "缺少判空",
                "--files", "src/app.py",
                "--verify", "单测通过",
                "--project-root", str(repo),
                cwd=repo,
            )
            res_hf_ok = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_hf_ok.returncode, 0, res_hf_ok.stdout + res_hf_ok.stderr)
            self.assertIn("本地磁盘核验", res_hf_ok.stdout)

            # 3) pre-commit hook：改 2 文件 -> 无包拦截、空模板拦截、1 字敷衍拦截、实质进展放行
            self.assertEqual(run_cli("install-hook", "--project-root", str(repo), cwd=repo).returncode, 0)
            (repo / "src" / "other.py").write_text("def other(): return 3\n", encoding="utf-8")
            run_git(repo, "add", "src/app.py", "src/other.py")
            self.assertNotEqual(run_git(repo, "commit", "-m", "wip: no pkg", check=False).returncode, 0)

            run_cli("new", "忽略目录兼容功能", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(run_git(repo, "commit", "-m", "wip: empty tpl", check=False).returncode, 0)

            pkg = [p for p in (repo / "doc" / "09-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            with (pkg / "02-进展.md").open("a", encoding="utf-8") as fh:
                fh.write("\n- x\n")
            self.assertNotEqual(run_git(repo, "commit", "-m", "wip: 1-char cheese", check=False).returncode, 0)

            fill_feature_artifacts(pkg, "忽略目录兼容功能")
            res_wip_ok = run_git(repo, "commit", "-m", "wip: with local progress", check=False)
            self.assertEqual(res_wip_ok.returncode, 0, res_wip_ok.stdout + res_wip_ok.stderr)

            # 4) archive：未同步静态文档 -> FAIL；同步后 -> ARCHIVE PASS 且 git status 无动态目录污染
            res_arch_fail = run_cli("archive", "忽略目录兼容功能", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_arch_fail.returncode, 0)
            self.assertIn("featureDocs", res_arch_fail.stderr)

            (repo / "doc" / "04-功能设计" / "核心逻辑.md").write_text("# 核心逻辑\n\n更新 app 与 other 行为契约。\n", encoding="utf-8")
            res_arch_ok = run_cli("archive", "忽略目录兼容功能", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_arch_ok.returncode, 0, res_arch_ok.stdout + res_arch_ok.stderr)
            self.assertIn("ARCHIVE PASS", res_arch_ok.stdout)
            self.assertNotIn("09-迭代变更", run_git(repo, "status", "--porcelain").stdout)

        # 5) 部分忽略（仅忽略 02-进行中/，不忽略已纳入 Git 的 hotfix记录.md）时，已跟踪 hotfix 不得跳过 Git diff 检查
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("def run(): return 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            (repo / ".gitignore").write_text("doc/09-迭代变更/02-进行中/\n", encoding="utf-8")
            run_cli(
                "hotfix",
                "--title", "旧历史修复",
                "--symptom", "旧问题",
                "--root-cause", "旧原因",
                "--files", "src/app.py",
                "--verify", "旧验证",
                "--project-root", str(repo),
                cwd=repo,
            )
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: tracked hotfix + ignored active dir")

            # 仅改 src/app.py 不改已跟踪的 hotfix记录.md -> 必须被 hotfix 门禁拦截（不得借历史同日条目绕过）
            (repo / "src" / "app.py").write_text("def run(): return 2\n", encoding="utf-8")
            res_tracked_block = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_tracked_block.returncode, 0)

    # ------------------------------------------------------------------
    # 9. 可插拔质量门禁（qualityGates）配置校验、执行、过滤、超时与不可豁免
    # ------------------------------------------------------------------
    def test_quality_gates_execution_validation_filtering_and_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            init_git_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            run_cli("init", "--profile", "full", "--project-root", str(repo), cwd=repo)
            cfg_path = repo / "doc" / ".godkey.json"
            base_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

            # 1) 非法 schema 必须清晰报错（bool 冒充数字、重复名称、未知字段、NaN/Infinity、cwd 绝对路径/穿越）
            for label, bad_gates, expect_kw in [
                ("bool timeout", [{"name": "lint", "command": "{python} -c \"pass\"", "timeout": True}], "timeout"),
                ("dup name", [{"name": "dup", "command": ["{python}", "-c", "pass"]}, {"name": "dup", "command": ["{python}", "-c", "pass"]}], "重复"),
                ("unknown key", [{"name": "lint", "command": ["{python}", "-c", "pass"], "timeoutSec": 10}], "未知字段"),
                ("escape cwd", [{"name": "esc", "command": ["{python}", "-c", "pass"], "cwd": ".."}], "路径穿越"),
                ("abs cwd", [{"name": "abs", "command": ["{python}", "-c", "pass"], "cwd": str(repo)}], "相对路径"),
            ]:
                cfg_path.write_text(json.dumps({**base_cfg, "qualityGates": bad_gates}, ensure_ascii=False, indent=2), encoding="utf-8")
                res_bad = run_cli("audit", "--project-root", str(repo), cwd=repo)
                self.assertNotEqual(res_bad.returncode, 0, label)
                self.assertIn(expect_kw, res_bad.stderr, label)

            cfg_path.write_text(
                json.dumps(
                    {
                        **base_cfg,
                        "qualityGates": [{"name": "nan-t", "command": ["{python}", "-c", "pass"], "timeout": float("nan")}],
                    },
                    ensure_ascii=False,
                    allow_nan=True,
                ),
                encoding="utf-8",
            )
            res_nan = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_nan.returncode, 0)
            self.assertIn("timeout", res_nan.stderr)

            # 2) 配置：字符串命令引号占位符 + whenChanged 根目录 **/*.py & src/**/*.py & 点目录 .github/** + advisory 软告警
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
            cfg_path.write_text(json.dumps(good_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: init with quality gates")

            # audit 应透出 qualityGates 摘要
            res_audit = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_audit.returncode, 0, res_audit.stdout + res_audit.stderr)
            self.assertIn("qualityGates (5 项启用)", res_audit.stdout)
            self.assertIn("core-check", res_audit.stdout)

            # 纯文档改动在 commit 模式下跳过 qualityGates
            (repo / "doc" / "04-功能设计" / "notes.md").write_text("# 笔记\n\n纯文档说明补充。\n", encoding="utf-8")
            res_pure_doc = run_cli("check-sync", "--mode", "commit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_pure_doc.returncode, 0, res_pure_doc.stdout + res_pure_doc.stderr)
            self.assertIn("跳过", res_pure_doc.stdout)

            # 非代码配置文件（ruff.toml）+ 根目录 root.py + github/x.py（非点目录）验证：
            # ruff.toml 不被误判为纯文档、**/*.py 命中 root.py、.github/** 不误命中 github/x.py
            (repo / "gate.ok").write_text("ok\n", encoding="utf-8")
            (repo / "ruff.toml").write_text("line-length = 100\n", encoding="utf-8")
            (repo / "root.py").write_text("R = 1\n", encoding="utf-8")
            (repo / "github").mkdir()
            (repo / "github" / "x.txt").write_text("not dotdir\n", encoding="utf-8")
            res_noncode = run_cli("check-sync", "--mode", "commit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_noncode.returncode, 0, res_noncode.stdout + res_noncode.stderr)
            self.assertTrue((repo / "py_glob.ran").is_file(), "**/*.py 应正向命中根目录 root.py")
            self.assertTrue((repo / "cfg.ran").is_file(), "ruff.toml 应触发 config-only 门禁")
            self.assertIn("[dotdir-only] SKIP", res_noncode.stdout)
            (repo / "gate.ok").unlink()

            # 建功能包 + 改源码 + 同步文档；gate.ok 缺失时 archive 必须阻断（即使写了 doc-sync-waiver 也不可绕过）
            run_cli("new", "质量门禁功能", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "09-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "质量门禁功能")
            (repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")

            res_arch_fail = run_cli("archive", "质量门禁功能", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_arch_fail.returncode, 0)
            self.assertIn("core-check", res_arch_fail.stderr)
            self.assertIn("[advisory]", res_arch_fail.stdout)
            self.assertIn("[dotdir-only] SKIP", res_arch_fail.stdout)

            # 创建 gate.ok 后 -> ARCHIVE PASS
            (repo / "gate.ok").write_text("ok\n", encoding="utf-8")
            res_arch_ok = run_cli("archive", "质量门禁功能", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_arch_ok.returncode, 0, res_arch_ok.stdout + res_arch_ok.stderr)
            self.assertIn("ARCHIVE PASS", res_arch_ok.stdout)
            self.assertIn("[core-check] PASS", res_arch_ok.stdout)

            # 3) 超时杀进程树保护（派生孙进程 + 合理 1.0s 超时）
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
            cfg_path.write_text(json.dumps(timeout_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
            (repo / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
            res_timeout = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_timeout.returncode, 0)
            self.assertIn("TIMEOUT", res_timeout.stderr)

    # ------------------------------------------------------------------
    # 10. 变更规模护栏（scopeLimits）：warnFiles / blockFiles / maxModules / hotfixMaxFiles
    # ------------------------------------------------------------------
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

            # 非法 scopeLimits（blockFiles < warnFiles、未知字段）必须清晰报错
            cfg_path.write_text(
                json.dumps({**base_cfg, "scopeLimits": {"warnFiles": 5, "blockFiles": 2}}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            res_bad_lim = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_bad_lim.returncode, 0)
            self.assertIn("blockFiles", res_bad_lim.stderr)

            cfg_path.write_text(
                json.dumps({**base_cfg, "scopeLimits": {"maxFiles": 10}}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            res_unk_lim = run_cli("audit", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_unk_lim.returncode, 0)
            self.assertIn("未知字段", res_unk_lim.stderr)

            # 合法配置：warnFiles=1, blockFiles=2, maxModulesPerPackage=1, hotfixMaxFiles=2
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
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: init scope limits")

            # 改 2 个源码文件（跨 2 个模块）+ 1 个测试文件 + 同步功能设计 -> 触发 warnFiles 与 maxModules 告警，但不触发 blockFiles
            (repo / "src" / "mod_a" / "a.py").write_text("X = 2\n", encoding="utf-8")
            (repo / "src" / "mod_b" / "a.py").write_text("X = 2\n", encoding="utf-8")
            (repo / "tests" / "test_a.py").write_text("def test_ok(): assert 2 == 2\n", encoding="utf-8")
            (repo / "doc" / "04-功能设计" / "sync.md").write_text("# 同步\n\n同步双模块调整说明。\n", encoding="utf-8")

            res_warn = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_warn.returncode, 0, res_warn.stdout + res_warn.stderr)
            self.assertIn("scopeLimits.warnFiles=1", res_warn.stdout)
            self.assertIn("scopeLimits.maxModulesPerPackage=1", res_warn.stdout)

            # 自定义 hotfixMaxFiles=2 允许 2 个业务文件走 hotfix
            run_cli(
                "hotfix",
                "--title", "双文件小修",
                "--symptom", "症状",
                "--root-cause", "根因",
                "--files", "src/mod_a/a.py, src/mod_b/a.py",
                "--verify", "验证通过",
                "--project-root", str(repo),
                cwd=repo,
            )
            res_hf = run_cli("check-sync", "--mode", "hotfix", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_hf.returncode, 0, res_hf.stdout + res_hf.stderr)

            # 再新增第 3 个源码文件 -> 超过 blockFiles=2 必须硬阻断（且 includeTests=True 会把测试文件也计入上限）
            (repo / "src" / "mod_a" / "b.py").write_text("Y = 1\n", encoding="utf-8")
            res_block = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_block.returncode, 0)
            self.assertIn("scopeLimits.blockFiles=2", res_block.stderr)

            # 删掉第 3 个源码文件，仅留 2 源码 + 1 测试；切换 includeTests=True 后总数=3 > 2 仍阻断
            (repo / "src" / "mod_a" / "b.py").unlink()
            cfg_path.write_text(
                json.dumps(
                    {
                        **base_cfg,
                        "scopeLimits": {"warnFiles": 1, "blockFiles": 2, "hotfixMaxFiles": 2, "includeTests": True},
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            res_inc_test = run_cli("check-sync", "--mode", "strict", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_inc_test.returncode, 0)
            self.assertIn("源码+测试文件", res_inc_test.stderr)

    # ------------------------------------------------------------------
    # 11. 边界联动：--staged 脏工作区提示、非 Git 仍跑 qualityGates、独立 review 包跳过 qualityGates
    # ------------------------------------------------------------------
    def test_quality_gates_staged_dirty_nongit_and_review_package(self) -> None:
        # 1) --staged 脏工作区提示 + 独立 review 包跳过 qualityGates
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
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            run_git(repo, "add", ".")
            run_git(repo, "commit", "-m", "chore: init")

            # 暂存一处改动 + 工作区再留未暂存改动 -> --staged 应提示工作区偏差且放行 commit 门禁
            (repo / "src" / "a.py").write_text("A = 2\n", encoding="utf-8")
            (repo / "doc" / "04-功能设计" / "a.md").write_text("# A\n\n更新 A 的业务行为说明。\n", encoding="utf-8")
            run_git(repo, "add", "src/a.py", "doc/04-功能设计/a.md")
            (repo / "src" / "a.py").write_text("A = 3\n", encoding="utf-8")
            res_staged = run_cli("check-sync", "--staged", "--mode", "commit", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_staged.returncode, 0, res_staged.stdout + res_staged.stderr)
            self.assertIn("未暂存改动", res_staged.stdout)
            self.assertIn("[always-ok-commit] PASS", res_staged.stdout)

            # 独立审查包 archive 应跳过 always-fail-archive
            run_cli("new", "审查_边界检查", "--type", "review", "--state", "active", "--project-root", str(repo), cwd=repo)
            rpkg = [p for p in (repo / "doc" / "09-迭代变更" / "02-进行中").iterdir() if "审查_边界检查" in p.name][0]
            (rpkg / "04-审查.md").write_text(
                "<!-- godkey-package-type: review -->\n# 独立审查报告\n\n## 视角 A\n已核查业务规则无缺陷。\n\n## 视角 B\n已盲审真实 diff，无破窗与测试污染。\n",
                encoding="utf-8",
            )
            res_rev = run_cli("archive", "审查_边界检查", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_rev.returncode, 0, res_rev.stdout + res_rev.stderr)
            self.assertIn("ARCHIVE PASS", res_rev.stdout)

        # 2) 非 Git 目录配置了 qualityGates 仍应执行（不因 non-git 被跳过）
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
                    ensure_ascii=False,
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

            # 1) 传入自带日期前缀的名称 -> 不应拼出重复 YYYY-MM-DD_YYYY-MM-DD_
            res1 = run_cli("new", "2026-12-16_重复日期功能", "--date", "2026-12-16", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res1.returncode, 0, res1.stderr)
            active_dir = repo / "doc" / "04-迭代变更" / "02-进行中"
            pkg1 = active_dir / "2026-12-16_重复日期功能"
            self.assertTrue(pkg1.is_dir(), list(active_dir.iterdir()))
            self.assertIn("# 方案：重复日期功能", (pkg1 / "01-方案.md").read_text(encoding="utf-8"))

            # 2) 同名（不带日期）再次创建应被防重拦截
            res_dup = run_cli("new", "重复日期功能", "--date", "2026-12-16", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_dup.returncode, 0)

            # 3) 双层日期前缀也剥离干净
            res2 = run_cli("new", "2026-12-15_2026-12-16_双日期功能", "--date", "2026-12-16", "--state", "active", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res2.returncode, 0, res2.stderr)
            self.assertTrue((active_dir / "2026-12-16_双日期功能").is_dir())

            # 4) 纯日期无后缀不应被剥成空串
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

            run_cli("new", "闭环验收测试", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "04-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "闭环验收测试")
            (repo / "src" / "calc.py").write_text("def add(a, b): return int(a) + int(b)\n", encoding="utf-8")
            with (repo / "doc" / "02-架构与设计.md").open("a", encoding="utf-8") as fh:
                fh.write("\n### 计算模块\n- `add(a, b)` 显式执行整数转换并求和。\n")

            # 1) 03-测试.md 存在未勾选自检项 -> 阻断归档
            (pkg / "03-测试.md").write_text(
                "# 测试：闭环验收测试\n\n## 二、测试报告\n- 运行 `python -m unittest` 覆盖整数与边界输入\n\n### 测试卫生与反 Goodhart 自检\n- [x] 已验证业务可观测行为\n- [ ] 本轮测试复现的全部自身实现缺陷已修复并复验清零\n",
                encoding="utf-8",
            )
            res_unchk = run_cli("archive", "闭环验收测试", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_unchk.returncode, 0)
            self.assertIn("未勾选", res_unchk.stderr)

            # 2) 03-测试.md 表格状态列存在 FAIL -> 阻断归档
            (pkg / "03-测试.md").write_text(
                "# 测试：闭环验收测试\n\n## 二、测试报告\n\n### 链路验证结果\n| 链路 | 测试文件 | 真实依赖说明 | 结果 |\n|---|---|---|---|\n| 核心计算 | tests/test_calc.py | 本地真实调用 | ❌ FAIL |\n\n### 自检\n- [x] 全部已核对\n",
                encoding="utf-8",
            )
            res_tfail = run_cli("archive", "闭环验收测试", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_tfail.returncode, 0)
            self.assertIn("FAIL", res_tfail.stderr)

            # 3) 显式标记 <!-- godkey-open-defects: 2 --> -> 阻断归档
            (pkg / "03-测试.md").write_text(
                "# 测试：闭环验收测试\n<!-- godkey-open-defects: 2 -->\n## 结果\n- 覆盖常规与边界用例，实跑全部通过\n- [x] 全部勾选\n",
                encoding="utf-8",
            )
            res_tag = run_cli("archive", "闭环验收测试", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_tag.returncode, 0)
            self.assertIn("godkey-open-defects", res_tag.stderr)

            # 恢复干净的 03-测试.md（含围栏代码块里的 `- [ ]` 示例不应误报）
            (pkg / "03-测试.md").write_text(
                "# 测试：闭环验收测试\n\n## 二、测试报告\n\n### 链路验证结果\n| 链路 | 测试文件 | 真实依赖说明 | 结果 |\n|---|---|---|---|\n| 核心计算 | tests/test_calc.py | 本地真实调用 | PASS |\n\n```markdown\n- [ ] 代码块内示例复选框不应误报\n```\n\n### 自检\n- [x] 本轮测试复现的全部自身实现缺陷已修复并复验清零\n",
                encoding="utf-8",
            )

            # 4) 04-审查.md 总体结论仍为 BLOCK -> 阻断归档
            (pkg / "04-审查.md").write_text(
                "# 审查：闭环验收测试\n\n## 二、残余风险\n- **总体结论**：BLOCK 待修复\n- **未清零 P0 / P1 统计**：P0 = 0，P1 = 0\n\n### 验收标准\n- [x] 视角 A/B 已完成\n",
                encoding="utf-8",
            )
            res_blk = run_cli("archive", "闭环验收测试", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_blk.returncode, 0)
            self.assertIn("总体结论", res_blk.stderr)

            # 5) 04-审查.md 未清零 P1 > 0 -> 阻断归档
            (pkg / "04-审查.md").write_text(
                "# 审查：闭环验收测试\n\n## 二、残余风险\n- **总体结论**：PASS\n- **未清零 P0 / P1 统计**：P0 = 0，P1 = 2\n\n### 验收标准\n- [x] 视角 A/B 已完成\n",
                encoding="utf-8",
            )
            res_p1 = run_cli("archive", "闭环验收测试", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_p1.returncode, 0)
            self.assertIn("P1=2", res_p1.stderr)

            # 6) 04-审查.md P1 清单条目状态为 待修复 -> 阻断归档
            (pkg / "04-审查.md").write_text(
                "# 审查：闭环验收测试\n\n## 二、残余风险\n- **总体结论**：PASS\n- **未清零 P0 / P1 统计**：P0 = 0，P1 = 0\n\n## 三、问题清单\n### P1 高优先级\n- src/calc.py:1 缺少异常类型校验 | 复检状态：待修复\n\n### 验收标准\n- [x] 视角 A/B 已完成\n",
                encoding="utf-8",
            )
            res_open_item = run_cli("archive", "闭环验收测试", "--project-root", str(repo), cwd=repo)
            self.assertNotEqual(res_open_item.returncode, 0)
            self.assertIn("P0/P1 清单条目", res_open_item.stderr)

            # 7) 真实闭环（含历史 BLOCK -> PASS 与 首轮未修复 -> 二轮已修复 PASS）-> ARCHIVE PASS
            (pkg / "04-审查.md").write_text(
                "# 审查：闭环验收测试\n\n## 二、残余风险\n- **总体结论**：首轮 BLOCK → 复检清零后 PASS\n- **P0 / P1 / P2 / P3 统计**：P0 = 0，P1 = 1（已全部修复清零），P2 = 0，P3 = 0\n\n## 三、问题清单\n### P1 高优先级\n- src/calc.py:1 缺少异常类型校验 | 复检状态：首轮待修复 → 二轮已修复 PASS\n\n### 验收标准\n- [x] 视角 A/B 与验证复现缺陷全部清零\n",
                encoding="utf-8",
            )
            res_pass = run_cli("archive", "闭环验收测试", "--project-root", str(repo), cwd=repo)
            self.assertEqual(res_pass.returncode, 0, res_pass.stdout + res_pass.stderr)
            self.assertIn("ARCHIVE PASS", res_pass.stdout)

            # 8) 独立只读审查包（--type review）允许带着 BLOCK 与 P0/P1 结论正常归档
            run_cli("new", "审查_现状审计", "--type", "review", "--state", "active", "--project-root", str(repo), cwd=repo)
            rpkg = [p for p in (repo / "doc" / "04-迭代变更" / "02-进行中").iterdir() if "审查_现状审计" in p.name][0]
            (rpkg / "04-审查.md").write_text(
                "<!-- godkey-package-type: review -->\n# 审查：现状审计\n\n## 二、残余风险\n- **总体结论**：BLOCK 待后续立项修复\n- **未清零 P0 / P1 统计**：P0 = 1，P1 = 3\n\n### P0 阻塞\n- src/calc.py:1 严重越界问题 | 复检状态：待修复\n\n### 验收标准\n- [ ] 待后续功能包修复后核销\n",
                encoding="utf-8",
            )
            res_rev = run_cli("archive", "审查_现状审计", "--project-root", str(repo), cwd=repo)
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

            run_cli("new", "对抗闭环回归", "--state", "active", "--project-root", str(repo), cwd=repo)
            pkg = [p for p in (repo / "doc" / "04-迭代变更" / "02-进行中").iterdir() if p.is_dir()][0]
            fill_feature_artifacts(pkg, "对抗闭环回归")
            (repo / "src" / "auth.py").write_text("def check(tok): return bool(tok)\n", encoding="utf-8")
            with (repo / "doc" / "02-架构与设计.md").open("a", encoding="utf-8") as fh:
                fh.write("\n### 鉴权模块\n- `check(tok)` 校验非空令牌。\n")

            # 1) 官方模板「测试计划 — 核心用例概要（预期结果）」填 FAIL / 失败 / Error 不得误杀，且「FAIL -> PASS」闭环与转义竖线正常放行
            (pkg / "03-测试.md").write_text(
                "# 测试：对抗闭环回归\n\n"
                "## 一、测试计划（测试流程 Pass 0~1）\n\n"
                "### 核心用例概要\n"
                "| 编号 | 场景 | 输入 / 操作 | 预期结果 | 优先级 |\n"
                "|---|---|---|---|---|\n"
                "| TC-03 | 异常路径 | 空令牌 | FAIL（阻断归档） | P1 |\n"
                "| TC-04 | 异常返回 | 非法格式 | 失败（返回 400） | P1 |\n\n"
                "## 二、测试报告（测试流程 Pass 5）\n\n"
                "### 链路验证结果\n"
                "| 链路 | 测试文件 | 命令（含转义 \\| 管道） | 结果 |\n"
                "|---|---|---|---|\n"
                "| 鉴权链路 | tests/test_auth.py | `echo a \\| pytest` | ❌ FAIL → ✅ PASS |\n\n"
                "### 测试卫生与反 Goodhart 自检\n"
                "- [x] 全部自检项与缺陷已清零\n",
                encoding="utf-8",
            )
            # 正常 PASS 含“无阻断问题，无需返工” + 箭头清零 P0/P1 + 描述含 status: failed 但复检状态已修复 -> 必须 PASS
            (pkg / "04-审查.md").write_text(
                "# 审查：对抗闭环回归\n\n"
                "## 二、残余风险\n"
                "- **总体结论**：PASS（经 1 次全量盲审 + 增量复核，无阻断问题，无需返工）\n"
                "- **未清零 P0 / P1 统计**：P0 = 1 -> 0，P1 = 2 -> 0\n\n"
                "## 三、问题清单\n"
                "### P1 高优先级\n"
                "- api.py:20 修复接口返回 status: failed 时漏处理 | 复检状态：已修复 PASS\n\n"
                "### 验收标准\n"
                "- [x] 全部清零\n",
                encoding="utf-8",
            )
            # 2) 验证各类高发漏报场景：先逐一检验必须 FAIL，再切回干净态检验 ARCHIVE PASS
            failing_test_cases = [
                # 含方括号/红点/汇总失败
                "# 测试：对抗闭环回归\n\n## 二、测试报告\n| 链路 | 结果 |\n|---|---|\n| A | [FAIL] |\n- [x] 已核\n",
                "# 测试：对抗闭环回归\n\n## 二、测试报告\n| 链路 | 结果 |\n|---|---|\n| B | 🔴 FAIL |\n- [x] 已核\n",
                "# 测试：对抗闭环回归\n\n## 二、测试报告\n| 链路 | 结果 |\n|---|---|\n| C | 2 passed, 1 failed |\n- [x] 已核\n",
            ]
            clean_test = (pkg / "03-测试.md").read_text(encoding="utf-8")
            clean_review = (pkg / "04-审查.md").read_text(encoding="utf-8")

            for body in failing_test_cases:
                (pkg / "03-测试.md").write_text(body, encoding="utf-8")
                res = run_cli("archive", "对抗闭环回归", "--project-root", str(repo), cwd=repo)
                self.assertNotEqual(res.returncode, 0, body)
            (pkg / "03-测试.md").write_text(clean_test, encoding="utf-8")

            failing_review_cases = [
                # 表格数据行含“状态”字样不得被误跳过
                "# 审查\n## 二、结论\n- **总体结论**：PASS\n## 三、问题清单\n### P1 高优先级\n| 来源 | 位置 | 问题描述 | 复检状态 |\n|---|---|---|---|\n| B | auth.py:42 | 登录状态机未校验过期 token | 待修复 |\n- [x] ok\n",
                # 四级子标题不得退出 P1 检查 + 粗体标签含括号备注
                "# 审查\n## 二、结论\n- **总体结论**：PASS\n## 三、问题清单\n### P1高优先级\n#### P1-1 登录越权\n- src/auth.py:1 缺校验 | **复检状态**：待修复（待二轮修复）\n- [x] ok\n",
                # 修复建议含 -> 不得截断前面的复检状态
                "# 审查\n## 二、结论\n- **总体结论**：PASS\n## 三、问题清单\n### P0阻塞\n- parser.py:88 | 复检状态：待修复 | 建议改为 fn() -> Result\n- [x] ok\n",
                # BLOCK 不得被同行“无未通过的单测”抵消
                "# 审查\n## 二、结论\n- **总体结论**：BLOCK（存在 1 项 P1 未修复；无未通过的单测）\n- [x] ok\n",
                # 混合统计行含 OPEN 与两位数 10 open、无空格中文 P0=1
                "# 审查\n## 二、结论\n- **总体结论**：PASS\n- **P0 / P1 统计**：P0 = 1（已全部修复），P1 = 1（OPEN）\n- [x] ok\n",
                "# 审查\n## 二、结论\n- **总体结论**：PASS\n- **P0 / P1 统计**：P0 = 0, P1 = 10（已全部修复，10 项未修复）\n- [x] ok\n",
                "# 审查\n## 二、结论\n- **总体结论**：PASS\n- **P0 / P1 统计**：当前P0=1，剩余P1=2\n- [x] ok\n",
                # 遗留待修 / 阻塞 属于未清零状态，必须阻断归档
                "# 审查\n## 二、结论\n- **总体结论**：PASS\n## 三、问题清单\n### P1 高优先级\n- src/auth.py:12 缺令牌刷新校验 | 复检状态：遗留待修（下版本处理）\n- [x] ok\n",
                "# 审查\n## 二、结论\n- **总体结论**：PASS\n## 三、问题清单\n### P0 阻塞\n- src/auth.py:18 越权读取 | 复检状态：阻塞（待确认）\n- [x] ok\n",
            ]
            for body in failing_review_cases:
                (pkg / "04-审查.md").write_text(body, encoding="utf-8")
                res = run_cli("archive", "对抗闭环回归", "--project-root", str(repo), cwd=repo)
                self.assertNotEqual(res.returncode, 0, body)

            # 3) 正则回溯安全：5000 空格失配必须在极短线性时间内完成且不误报
            (pkg / "04-审查.md").write_text(
                clean_review + "\n### P1 高优先级\n- src/auth.py:2 status:" + (" " * 5000) + "PASS\n",
                encoding="utf-8",
            )
            t0 = time.monotonic()
            res_ok = run_cli("archive", "对抗闭环回归", "--project-root", str(repo), cwd=repo)
            elapsed = time.monotonic() - t0
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)
            self.assertIn("ARCHIVE PASS", res_ok.stdout)
            self.assertLess(elapsed, 5.0, f"suspected ReDoS: elapsed={elapsed:.2f}s")


if __name__ == "__main__":
    unittest.main()
