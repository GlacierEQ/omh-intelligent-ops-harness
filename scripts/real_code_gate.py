#!/usr/bin/env python3
"""Fail-closed AST and foundation verification gate ensuring real, non-placeholder code."""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tokenize
from dataclasses import asdict, dataclass
from pathlib import Path

SKIP_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "node_modules",
        "dist",
        "build",
        ".scratch",
        "tests",
        "test",
        "__tests__",
    }
)

FORBIDDEN_CALLS = frozenset({"eval", "exec", "breakpoint"})
PLACEHOLDER_COMMENT_RE = re.compile(
    r"\b(?:TODO|FIXME|TBD|PLACEHOLDER|XXX|HACK|STUB|DUMMY)\b",
    re.IGNORECASE,
)
LOCKFILE_NAMES = frozenset(
    {
        "uv.lock",
        "poetry.lock",
        "Pipfile.lock",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "bun.lock",
        "Cargo.lock",
        "go.sum",
    }
)
UNPINNED_ACTION_RE = re.compile(r"uses:\s*[^\s#]+@(?:main|master|HEAD)\b")


@dataclass(frozen=True)
class GateViolation:
    code: str
    path: str
    line: int
    detail: str


def _cyclomatic_complexity(node: ast.AST) -> int:
    complexity = 1
    for child in ast.walk(node):
        if isinstance(
            child,
            (
                ast.If,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.With,
                ast.AsyncWith,
                ast.ExceptHandler,
                ast.IfExp,
                ast.Assert,
            ),
        ):
            complexity += 1
        elif isinstance(child, ast.BoolOp):
            complexity += len(child.values) - 1
        elif isinstance(child, ast.comprehension):
            complexity += 1 + len(child.ifs)
        elif isinstance(child, ast.Match):
            complexity += max(0, len(child.cases) - 1)
    return complexity


def _is_exception_class(node: ast.ClassDef) -> bool:
    for base in node.bases:
        if isinstance(base, ast.Name) and (
            base.id.endswith("Error") or base.id.endswith("Exception")
        ):
            return True
        if isinstance(base, ast.Attribute) and (
            base.attr.endswith("Error") or base.attr.endswith("Exception")
        ):
            return True
    return False


def _is_protocol_or_abstract(node: ast.AST) -> bool:
    if isinstance(node, ast.ClassDef):
        for base in node.bases:
            name = base.id if isinstance(base, ast.Name) else getattr(base, "attr", "")
            if name in {"Protocol", "ABC"}:
                return True
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        for dec in node.decorator_list:
            name = dec.id if isinstance(dec, ast.Name) else getattr(dec, "attr", "")
            if name in {"abstractmethod", "overload"}:
                return True
    return False


def _effective_body(body: list[ast.stmt]) -> list[ast.stmt]:
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        return body[1:]
    return body


def _is_stub_body(stmts: list[ast.stmt]) -> str | None:
    if not stmts:
        return "empty_body"
    if len(stmts) != 1:
        return None
    only = stmts[0]
    if isinstance(only, ast.Pass):
        return "pass_stub"
    if (
        isinstance(only, ast.Expr)
        and isinstance(only.value, ast.Constant)
        and only.value.value is Ellipsis
    ):
        return "ellipsis_stub"
    if isinstance(only, ast.Raise) and only.exc is not None:
        exc = only.exc
        if isinstance(exc, ast.Name) and exc.id == "NotImplementedError":
            return "not_implemented_stub"
        if (
            isinstance(exc, ast.Call)
            and isinstance(exc.func, ast.Name)
            and exc.func.id == "NotImplementedError"
        ):
            return "not_implemented_stub"
    return None


def _inspect_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    rel_path: str,
    max_complexity: int,
    in_protocol: bool,
) -> list[GateViolation]:
    violations: list[GateViolation] = []
    if not in_protocol and not _is_protocol_or_abstract(node):
        stub_kind = _is_stub_body(_effective_body(node.body))
        if stub_kind is not None:
            violations.append(
                GateViolation(
                    code="stub-function",
                    path=rel_path,
                    line=node.lineno,
                    detail=f"function '{node.name}' has stub body ({stub_kind})",
                )
            )
    score = _cyclomatic_complexity(node)
    if score > max_complexity:
        violations.append(
            GateViolation(
                code="complexity-exceeded",
                path=rel_path,
                line=node.lineno,
                detail=f"function '{node.name}' complexity {score} exceeds limit {max_complexity}",
            )
        )
    return violations


def _inspect_ast(tree: ast.Module, rel_path: str, max_complexity: int) -> list[GateViolation]:
    violations: list[GateViolation] = []

    def walk_block(nodes: list[ast.stmt], in_protocol: bool = False) -> None:
        for stmt in nodes:
            if isinstance(stmt, ast.ClassDef):
                proto = in_protocol or _is_protocol_or_abstract(stmt)
                if not proto and not _is_exception_class(stmt):
                    stub_kind = _is_stub_body(_effective_body(stmt.body))
                    if stub_kind is not None:
                        violations.append(
                            GateViolation(
                                code="stub-class",
                                path=rel_path,
                                line=stmt.lineno,
                                detail=f"class '{stmt.name}' has stub body ({stub_kind})",
                            )
                        )
                walk_block(stmt.body, in_protocol=proto)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.extend(
                    _inspect_function(stmt, rel_path, max_complexity, in_protocol)
                )

    walk_block(tree.body)

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            violations.append(
                GateViolation(
                    code="bare-except",
                    path=rel_path,
                    line=node.lineno,
                    detail="bare 'except:' clause is forbidden",
                )
            )
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in FORBIDDEN_CALLS
        ):
            violations.append(
                GateViolation(
                    code="forbidden-call",
                    path=rel_path,
                    line=node.lineno,
                    detail=f"call to '{node.func.id}()' is forbidden in production code",
                )
            )
    return violations


def _inspect_comments(source: str, rel_path: str) -> list[GateViolation]:
    violations: list[GateViolation] = []
    reader = io.StringIO(source).readline
    for token in tokenize.generate_tokens(reader):
        if token.type == tokenize.COMMENT:
            match = PLACEHOLDER_COMMENT_RE.search(token.string)
            if match is not None:
                violations.append(
                    GateViolation(
                        code="placeholder-comment",
                        path=rel_path,
                        line=token.start[0],
                        detail=f"placeholder marker '{match.group(0)}' in comment",
                    )
                )
    return violations


def collect_python_files(repo_root: Path) -> list[Path]:
    collected: list[Path] = []
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            if name.endswith(".py"):
                candidate = Path(root) / name
                if not (candidate.is_symlink() and not candidate.exists()):
                    collected.append(candidate)
    return collected


def check_broken_symlinks(repo_root: Path) -> list[GateViolation]:
    violations: list[GateViolation] = []
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = sorted(d for d in dirs if d not in {".git", ".venv", "venv", "node_modules"})
        for entry in sorted(dirs) + sorted(files):
            candidate = Path(root) / entry
            if candidate.is_symlink() and not candidate.exists():
                rel = str(candidate.relative_to(repo_root))
                violations.append(
                    GateViolation(
                        code="broken-symlink",
                        path=rel,
                        line=0,
                        detail=f"broken symlink: {rel}",
                    )
                )
    return violations


def _check_gitignore(repo_root: Path) -> list[GateViolation]:
    gitignore = repo_root / ".gitignore"
    if not gitignore.is_file():
        return [GateViolation("missing-gitignore", ".gitignore", 0, ".gitignore is missing")]
    if not (repo_root / ".git").exists():
        return []
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "check-ignore", ".env"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return [
            GateViolation(
                "env-not-ignored",
                ".gitignore",
                0,
                ".env is not ignored by .gitignore",
            )
        ]
    return []


def _check_workflows(repo_root: Path) -> list[GateViolation]:
    workflows_dir = repo_root / ".github" / "workflows"
    workflow_files = (
        sorted(list(workflows_dir.glob("*.yml")) + list(workflows_dir.glob("*.yaml")))
        if workflows_dir.is_dir()
        else []
    )
    if not workflow_files:
        return [
            GateViolation("missing-ci", ".github/workflows", 0, "no GitHub Actions workflow found")
        ]
    violations: list[GateViolation] = []
    for wf in workflow_files:
        text = wf.read_text(encoding="utf-8", errors="replace")
        rel = str(wf.relative_to(repo_root))
        if "permissions:" not in text:
            violations.append(
                GateViolation("ci-missing-permissions", rel, 0, "CI lacks explicit permissions")
            )
        for lineno, line in enumerate(text.splitlines(), start=1):
            if UNPINNED_ACTION_RE.search(line):
                violations.append(
                    GateViolation(
                        "ci-unpinned-action",
                        rel,
                        lineno,
                        "CI action references mutable branch tag (@main/@master/@HEAD)",
                    )
                )
    return violations


def _check_tests_and_lockfile(repo_root: Path) -> list[GateViolation]:
    violations: list[GateViolation] = []
    has_tests = any(
        (repo_root / d).is_dir() and any((repo_root / d).rglob("test_*.py"))
        for d in ("tests", "test")
    ) or any(repo_root.rglob("test_*.py"))
    if not has_tests:
        violations.append(GateViolation("missing-tests", "tests", 0, "no test files found"))
    if not any((repo_root / lock).is_file() for lock in LOCKFILE_NAMES):
        violations.append(GateViolation("missing-lockfile", ".", 0, "no dependency lockfile found"))
    return violations


def check_foundation(repo_root: Path) -> list[GateViolation]:
    return (
        _check_gitignore(repo_root)
        + _check_workflows(repo_root)
        + _check_tests_and_lockfile(repo_root)
    )


def run_gate(
    repo_root: Path,
    *,
    max_complexity: int = 15,
    require_foundation: bool = False,
) -> dict[str, object]:
    resolved = repo_root.resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"Repository path does not exist: {resolved}")

    violations: list[GateViolation] = []
    violations.extend(check_broken_symlinks(resolved))

    py_files = collect_python_files(resolved)
    if not py_files:
        violations.append(
            GateViolation("no-python-source", ".", 0, "no production Python files found")
        )

    hasher = hashlib.sha256()
    for path in py_files:
        rel = str(path.relative_to(resolved))
        raw = path.read_bytes()
        hasher.update(rel.encode("utf-8") + b"\0" + raw + b"\0")
        source = raw.decode("utf-8", errors="strict")
        try:
            tree = ast.parse(source, filename=rel)
        except SyntaxError as exc:
            violations.append(
                GateViolation("syntax-error", rel, exc.lineno or 0, str(exc.msg))
            )
            continue
        violations.extend(_inspect_ast(tree, rel, max_complexity))
        violations.extend(_inspect_comments(source, rel))

    if require_foundation:
        violations.extend(check_foundation(resolved))

    return {
        "status": "PASS" if not violations else "FAIL",
        "repo": str(resolved),
        "files_scanned": len(py_files),
        "source_sha256": hasher.hexdigest(),
        "violation_count": len(violations),
        "violations": [asdict(item) for item in violations],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="Repository root to verify")
    parser.add_argument(
        "--max-complexity",
        type=int,
        default=15,
        help="Maximum allowed McCabe cyclomatic complexity per function",
    )
    parser.add_argument(
        "--check-foundation",
        action="store_true",
        help="Also enforce universal bootstrap foundation checks (.gitignore, CI, tests, lockfile)",
    )
    parser.add_argument("--json", action="store_true", help="Emit structured JSON receipt")
    args = parser.parse_args(argv)

    try:
        report = run_gate(
            args.repo,
            max_complexity=args.max_complexity,
            require_foundation=args.check_foundation,
        )
    except (FileNotFoundError, UnicodeDecodeError) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}), file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"REAL_CODE_GATE: {report['status']} "
            f"(files={report['files_scanned']}, violations={report['violation_count']}, "
            f"sha256={str(report['source_sha256'])[:12]})"
        )
        for item in report["violations"]:
            assert isinstance(item, dict)
            print(f"  [{item['code']}] {item['path']}:{item['line']} — {item['detail']}")

    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
