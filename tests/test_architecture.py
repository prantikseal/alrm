import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_SRC_ROOT = REPO_ROOT / "src"

_ALRM_SUBMODULES = frozenset({"service", "types", "errors", "internal", "cli"})
_CLI_ALLOWED_PREFIXES = ("alrm.service", "alrm.types", "alrm.errors", "alrm.cli")
_INTERNAL_FORBIDDEN_PREFIXES = ("alrm.cli", "alrm.service")
_ROOT_FORBIDDEN_PREFIXES = ("alrm.internal", "alrm.service", "alrm.cli")
_STDLIB_MODULES = frozenset(sys.stdlib_module_names) | {"__future__"}


def _module_names(path: Path, src_root: Path) -> tuple[str, str]:
    relative = path.relative_to(src_root).with_suffix("")
    parts = list(relative.parts)
    is_package = parts[-1] == "__init__"
    if is_package:
        parts.pop()
    module_name = ".".join(parts)
    package_name = module_name if is_package else module_name.rpartition(".")[0]
    return module_name, package_name


def _resolve_import_from(node: ast.ImportFrom, package_name: str) -> str | None:
    if node.level == 0:
        return node.module or ""
    package_parts = package_name.split(".") if package_name else []
    if node.level > len(package_parts):
        return None
    resolved_parts = package_parts[: len(package_parts) - (node.level - 1)]
    if node.module:
        resolved_parts.extend(node.module.split("."))
    return ".".join(resolved_parts)


def _has_prefix(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(f"{prefix}.")


def _imported_modules(node: ast.Import | ast.ImportFrom, package_name: str) -> list[str] | None:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    base = _resolve_import_from(node, package_name)
    if base is None:
        return None
    targets = [base] if base else []
    for alias in node.names:
        if alias.name == "*":
            continue
        if base == "alrm" and alias.name in _ALRM_SUBMODULES:
            targets.append(f"alrm.{alias.name}")
        elif node.level > 0:
            targets.append(f"{base}.{alias.name}" if base else alias.name)
    return targets


def _dependency_violation(source_module: str, imported_module: str) -> str | None:
    is_cli = _has_prefix(source_module, "alrm.cli")
    is_internal = _has_prefix(source_module, "alrm.internal")
    is_root_module = source_module in {"alrm.types", "alrm.errors"}
    is_service = source_module == "alrm.service"

    if imported_module.startswith("alrm."):
        if is_cli and not any(_has_prefix(imported_module, p) for p in _CLI_ALLOWED_PREFIXES):
            return f"cli module may only import public contract modules, not {imported_module}"
        if is_internal and any(
            _has_prefix(imported_module, p) for p in _INTERNAL_FORBIDDEN_PREFIXES
        ):
            return f"internal module must not import {imported_module}"
        if is_root_module and any(
            _has_prefix(imported_module, p) for p in _ROOT_FORBIDDEN_PREFIXES
        ):
            return f"types/errors module must not import {imported_module}"
        if is_service and _has_prefix(imported_module, "alrm.cli"):
            return f"service module must not import {imported_module}"

    top_level = imported_module.split(".", 1)[0]
    if top_level not in _STDLIB_MODULES and top_level != "alrm":
        return f"third-party import is not allowed: {top_level}"
    return None


def _violations_for_file(path: Path, src_root: Path) -> list[str]:
    display_path = path.relative_to(src_root)
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(display_path))
    except SyntaxError as error:
        return [f"{display_path}:{error.lineno}: cannot parse module: {error.msg}"]

    module_name, package_name = _module_names(path, src_root)
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        targets = _imported_modules(node, package_name)
        if targets is None:
            violations.append(f"{display_path}:{node.lineno}: invalid relative import")
            continue
        for imported_module in targets:
            violation = _dependency_violation(module_name, imported_module)
            if violation is not None:
                violations.append(f"{display_path}:{node.lineno}: {module_name}: {violation}")
    return violations


def check_architecture(src_root: Path) -> list[str]:
    alrm_root = src_root / "alrm"
    python_files = sorted(alrm_root.rglob("*.py"))
    if not python_files:
        return [f"{src_root}: no Python files found under alrm/"]

    violations: list[str] = []
    for path in python_files:
        violations.extend(_violations_for_file(path, src_root))
    return sorted(violations)


def _write_module(tmp_path: Path, relative_path: str, source: str) -> None:
    target = tmp_path / "src" / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")


def test_given_clean_layered_tree_when_checking_architecture_then_no_violations(
    tmp_path: Path,
) -> None:
    _write_module(tmp_path, "alrm/__init__.py", "")
    _write_module(tmp_path, "alrm/types.py", "from dataclasses import dataclass\n")
    _write_module(tmp_path, "alrm/errors.py", "")
    _write_module(tmp_path, "alrm/internal/__init__.py", "")
    _write_module(
        tmp_path, "alrm/internal/util.py", "def parse(value: str) -> str:\n    return value\n"
    )
    _write_module(
        tmp_path,
        "alrm/internal/store.py",
        "from alrm.types import Alarm\nfrom ..errors import AppError\n",
    )
    _write_module(
        tmp_path,
        "alrm/service.py",
        "from alrm import types\nfrom alrm.internal import util\n",
    )
    _write_module(tmp_path, "alrm/cli/__init__.py", "")
    _write_module(tmp_path, "alrm/cli/presenter.py", "")
    _write_module(
        tmp_path,
        "alrm/cli/parser.py",
        "import argparse\nfrom ..service import AlarmService\nfrom .presenter import render\n",
    )

    assert check_architecture(tmp_path / "src") == []


def test_given_cli_importing_internal_when_checking_then_reports_violation(tmp_path: Path) -> None:
    _write_module(tmp_path, "alrm/__init__.py", "")
    _write_module(tmp_path, "alrm/cli/parser.py", "from alrm.internal.store import AlarmStore\n")

    violations = check_architecture(tmp_path / "src")

    assert any("cli module may only import public contract modules" in v for v in violations)
    assert any("alrm.internal.store" in v for v in violations)


def test_given_cli_from_alrm_import_internal_when_checking_then_reports_violation(
    tmp_path: Path,
) -> None:
    _write_module(tmp_path, "alrm/__init__.py", "")
    _write_module(tmp_path, "alrm/cli/parser.py", "from alrm import internal\n")

    violations = check_architecture(tmp_path / "src")

    assert any("cli module may only import public contract modules" in v for v in violations)


def test_given_internal_importing_service_or_cli_when_checking_then_reports_violations(
    tmp_path: Path,
) -> None:
    _write_module(tmp_path, "alrm/__init__.py", "")
    _write_module(tmp_path, "alrm/internal/store.py", "from alrm.service import AlarmService\n")
    _write_module(tmp_path, "alrm/internal/reader.py", "from ..cli.parser import build_parser\n")

    violations = check_architecture(tmp_path / "src")

    assert any("alrm/internal/store.py" in v and "alrm.service" in v for v in violations)
    assert any("alrm/internal/reader.py" in v and "alrm.cli.parser" in v for v in violations)


def test_given_types_or_errors_importing_higher_layers_when_checking_then_reports_violations(
    tmp_path: Path,
) -> None:
    _write_module(tmp_path, "alrm/__init__.py", "")
    _write_module(tmp_path, "alrm/types.py", "from .service import AlarmService\n")
    _write_module(tmp_path, "alrm/errors.py", "from . import internal\n")

    violations = check_architecture(tmp_path / "src")

    assert any("alrm/types.py" in v and "alrm.service" in v for v in violations)
    assert any("alrm/errors.py" in v and "alrm.internal" in v for v in violations)


def test_given_service_importing_cli_when_checking_then_reports_violation(tmp_path: Path) -> None:
    _write_module(tmp_path, "alrm/__init__.py", "")
    _write_module(tmp_path, "alrm/service.py", "from alrm.cli import main\n")

    violations = check_architecture(tmp_path / "src")

    assert any("alrm/service.py" in v and "alrm.cli" in v for v in violations)


def test_given_third_party_import_when_checking_then_reports_violation(tmp_path: Path) -> None:
    _write_module(tmp_path, "alrm/__init__.py", "")
    _write_module(
        tmp_path, "alrm/internal/util.py", "import requests\nfrom yaml import safe_load\n"
    )

    violations = check_architecture(tmp_path / "src")

    assert any("third-party import is not allowed: requests" in v for v in violations)
    assert any("third-party import is not allowed: yaml" in v for v in violations)


def test_given_syntax_error_or_empty_tree_when_checking_then_reports_violation(
    tmp_path: Path,
) -> None:
    empty_violations = check_architecture(tmp_path / "src")
    _write_module(tmp_path, "alrm/__init__.py", "def broken(:\n")

    syntax_violations = check_architecture(tmp_path / "src")

    assert any("no Python files found" in v for v in empty_violations)
    assert any("cannot parse module" in v for v in syntax_violations)


def test_given_real_alrm_package_when_checking_architecture_then_no_violations() -> None:
    assert check_architecture(REAL_SRC_ROOT) == []
