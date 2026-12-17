"""分层依赖门禁：用静态 AST 扫描锁住 Core 的依赖方向。

分层约定（由内向外，只允许外层依赖内层）：

- 纯领域/内核：``domain``、``instruments``、``evidence_policy``（只依赖标准库、第三方与自身）
- 基础配置：``paths``、``config``（可依赖纯领域/内核，不得依赖 storage 或业务服务）
- 存储层：``storage``（只依赖领域/内核/基础配置，不得依赖业务服务或 api）
- 业务服务：包顶层其余模块（可依赖 domain/storage/paths，不得依赖 api）
- 接口层：``api``（唯一可依赖业务服务的层；子模块不得在 import 期反向 import ``api.app``）
- 入口：``__main__``（可依赖 api/storage/config）

同时要求包顶层模块之间无循环依赖。测试只读源码 AST，不启动应用。
"""

from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

PACKAGE = "investment_steward_core"
CORE_DIR = Path(__file__).resolve().parents[1] / "src" / PACKAGE

PURE_LAYERS = {"domain", "instruments", "evidence_policy"}
FOUNDATION_LAYERS = {"paths", "config"}
STORAGE_LAYERS = {"storage"}
API_LAYER = "api"
ENTRYPOINT = "__main__"


@dataclass(frozen=True)
class ImportRecord:
    module: str
    lineno: int
    nested: bool
    targets: tuple[str, ...]


def _module_name(path: Path) -> str:
    rel = path.relative_to(CORE_DIR).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _known_modules() -> set[str]:
    return {
        _module_name(path)
        for path in CORE_DIR.rglob("*.py")
        if "__pycache__" not in path.parts
    }


def _resolve_from(module: str, is_package: bool, level: int, node_module: str | None) -> str:
    if level == 0:
        return node_module or ""
    package = module if is_package else module.rsplit(".", 1)[0]
    parts = package.split(".")
    if level > 1:
        parts = parts[: -(level - 1)]
    base = ".".join(parts)
    return f"{base}.{node_module}" if node_module else base


def _extract_imports(path: Path, module: str, is_package: bool, known: set[str]) -> list[ImportRecord]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: list[ImportRecord] = []

    def visit(node: ast.AST, nested: bool) -> None:
        if isinstance(node, ast.Import):
            targets: list[str] = []
            for alias in node.names:
                if alias.name == PACKAGE or alias.name.startswith(PACKAGE + "."):
                    targets.append(alias.name[len(PACKAGE) + 1 :] or "<root>")
            if targets:
                out.append(ImportRecord(module, node.lineno, nested, tuple(targets)))
            return
        if isinstance(node, ast.ImportFrom):
            base = _resolve_from(module, is_package, node.level, node.module)
            targets = []
            if base == PACKAGE or base.startswith(PACKAGE + "."):
                targets.append(base[len(PACKAGE) + 1 :] or "<root>")
                for alias in node.names:
                    candidate = f"{base}.{alias.name}"
                    if candidate in known:
                        targets.append(candidate[len(PACKAGE) + 1 :])
            if targets:
                out.append(ImportRecord(module, node.lineno, nested, tuple(targets)))
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for child in ast.iter_child_nodes(node):
                visit(child, True)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, nested)

    visit(tree, False)
    return out


def _collect_imports() -> dict[str, list[ImportRecord]]:
    known = _known_modules()
    records: dict[str, list[ImportRecord]] = {}
    for path in sorted(CORE_DIR.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        module = _module_name(path)
        is_package = path.name == "__init__.py"
        records[module] = _extract_imports(path, module, is_package, known)
    return records


IMPORTS = _collect_imports()
MODULES = tuple(sorted(IMPORTS))


def _top(short_module: str) -> str:
    return short_module.split(".", 1)[0]


def _imported_tops(module: str) -> set[str]:
    return {_top(target) for rec in IMPORTS[module] for target in rec.targets}


def _violations(module_filter, allowed_tops: set[str]) -> list[str]:
    out: list[str] = []
    for module in MODULES:
        if not module_filter(_top(module)):
            continue
        for rec in IMPORTS[module]:
            for target in rec.targets:
                target_top = _top(target)
                if target_top == "<root>" or target_top in allowed_tops:
                    continue
                out.append(f"{module}:{rec.lineno} -> {target}")
    return out


def test_domain_and_foundation_do_not_depend_upwards():
    pure_allowed = set(PURE_LAYERS)
    foundation_allowed = PURE_LAYERS | FOUNDATION_LAYERS
    violations = _violations(lambda top: top in PURE_LAYERS, pure_allowed)
    violations += _violations(lambda top: top in FOUNDATION_LAYERS, foundation_allowed)
    assert not violations, "纯领域/基础层出现了向上依赖:\n" + "\n".join(violations)


def test_storage_depends_only_on_domain_foundation_and_storage():
    allowed = PURE_LAYERS | FOUNDATION_LAYERS | STORAGE_LAYERS
    violations = _violations(lambda top: top in STORAGE_LAYERS, allowed)
    assert not violations, "storage 层出现了向上依赖:\n" + "\n".join(violations)


def test_only_api_package_imports_api():
    violations = _violations(
        lambda top: top not in API_LAYER and top != ENTRYPOINT,
        allowed_tops=set(),
    )
    api_violations = [
        item
        for item in violations
        if item.rsplit(" -> ", 1)[1].split(".", 1)[0] == API_LAYER
    ]
    assert not api_violations, "api 之外的模块反向依赖了 api:\n" + "\n".join(api_violations)


def test_no_cycle_between_top_level_buckets():
    graph: dict[str, set[str]] = defaultdict(set)
    for module, records in IMPORTS.items():
        src = _top(module)
        for rec in records:
            for target in rec.targets:
                dst = _top(target)
                if dst != src and dst != "<root>":
                    graph[src].add(dst)

    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    def strongconnect(node: str) -> None:
        index[node] = low[node] = len(index)
        stack.append(node)
        on_stack.add(node)
        for nxt in sorted(graph.get(node, ())):
            if nxt not in index:
                strongconnect(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1:
                components.append(sorted(component))

    for node in sorted(graph):
        if node not in index:
            strongconnect(node)
    assert not components, f"包顶层存在循环依赖: {components}"


def test_api_submodules_do_not_import_app_at_module_load_time():
    violations: list[str] = []
    for module in MODULES:
        if _top(module) != API_LAYER or module in {"api", "api.app"}:
            continue
        for rec in IMPORTS[module]:
            if any(
                target == "api.app" or target.startswith("api.app.") for target in rec.targets
            ) and not rec.nested:
                violations.append(f"{module}:{rec.lineno} imports api.app at module scope")
    assert not violations, "子路由/依赖模块在 import 期反向依赖 api.app:\n" + "\n".join(violations)


def test_sibling_processes_do_not_import_core_or_each_other():
    """兄弟进程（agent-worker / plugin-runner / relay）只经 HTTP/JSON-RPC 协作，不互相 import。"""
    apps_root = Path(__file__).resolve().parents[3] / "apps"
    own_packages = {
        "agent-worker": "investment_steward_agent_worker",
        "plugin-runner": "investment_steward_plugin_runner",
        "relay": None,
    }
    violations: list[str] = []
    for app, own_package in own_packages.items():
        src = apps_root / app / "src"
        if not src.exists():
            continue
        forbidden = {"investment_steward_core"} | {
            pkg for pkg in own_packages.values() if pkg is not None and pkg != own_package
        }
        for path in sorted(src.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for name in names:
                    top = name.split(".", 1)[0]
                    if top in forbidden:
                        violations.append(f"{app}/{path.name}:{node.lineno} imports {name}")
    assert not violations, "兄弟进程出现跨包导入:\n" + "\n".join(violations)
