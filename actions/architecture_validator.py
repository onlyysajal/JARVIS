"""Local, non-executing architecture and design-pattern checks for Python projects."""

from __future__ import annotations

import ast
import os
from collections import Counter
from pathlib import Path


_SKIP_DIRS = {
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__",
    "build", "dist", ".pytest_cache",
}
_MAX_FILES = 2500
_MAX_FILE_BYTES = 1_000_000


def _python_files(root: Path) -> list[Path]:
    files = []
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not d.startswith("."))
        for name in sorted(names):
            path = Path(current) / name
            if name.endswith(".py") and not path.is_symlink():
                if len(files) == _MAX_FILES:
                    raise ValueError(f"Project contains more than {_MAX_FILES} Python files.")
                files.append(path)
    return files


def _module_name(path: Path, root: Path) -> tuple[str, bool]:
    relative = path.relative_to(root).with_suffix("")
    is_package = relative.name == "__init__"
    parts = relative.parts[:-1] if is_package else relative.parts
    return ".".join(parts), is_package


def _local_imports(tree: ast.AST, module: str, is_package: bool, modules: set[str]) -> set[str]:
    edges = set()
    package_parts = module.split(".") if is_package else module.split(".")[:-1]

    def add_candidate(name: str) -> None:
        if name in modules and name != module:
            edges.add(name)
        else:
            prefix = name + "." if name else ""
            edges.update(candidate for candidate in modules
                         if candidate.startswith(prefix) and candidate != module)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                for end in range(len(parts), 0, -1):
                    candidate = ".".join(parts[:end])
                    if candidate in modules:
                        edges.add(candidate)
                        break
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                keep = len(package_parts) - node.level + 1
                if keep < 0:
                    continue
                base_parts = package_parts[:keep]
            else:
                base_parts = []
            if node.module:
                base_parts.extend(node.module.split("."))
            base = ".".join(base_parts)
            if base:
                add_candidate(base)
            for alias in node.names:
                candidate = ".".join(part for part in (base, alias.name) if part)
                if candidate in modules:
                    add_candidate(candidate)
    return edges


def _cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    visited: set[str] = set()
    order: list[str] = []
    for start in graph:
        if start in visited:
            continue
        visited.add(start)
        stack = [(start, iter(graph.get(start, set()) & graph.keys()))]
        while stack:
            node, neighbors = stack[-1]
            neighbor = next(neighbors, None)
            if neighbor is None:
                order.append(node)
                stack.pop()
            elif neighbor not in visited:
                visited.add(neighbor)
                stack.append((neighbor, iter(graph.get(neighbor, set()) & graph.keys())))

    reverse: dict[str, set[str]] = {node: set() for node in graph}
    for node, neighbors in graph.items():
        for neighbor in neighbors:
            if neighbor in reverse:
                reverse[neighbor].add(node)

    assigned: set[str] = set()
    result: list[list[str]] = []
    for start in reversed(order):
        if start in assigned:
            continue
        component = []
        stack = [start]
        assigned.add(start)
        while stack:
            node = stack.pop()
            component.append(node)
            for neighbor in reverse[node]:
                if neighbor not in assigned:
                    assigned.add(neighbor)
                    stack.append(neighbor)
        if len(component) > 1 or start in graph.get(start, set()):
            result.append(sorted(component))
    return result


def _pattern_report(classes: list[tuple[str, ast.ClassDef]], functions: list[tuple[str, ast.AST]],
                    pattern: str) -> str:
    requested = pattern.strip().lower()
    supported = {"singleton", "factory", "observer", "strategy"}
    if requested not in supported and requested != "all":
        return "Choose a pattern: singleton, factory, observer, strategy, or all."

    def label(qualified_name: str) -> str:
        filename, _, symbol = qualified_name.rpartition(":")
        return f"{symbol} ({filename})" if filename else qualified_name

    results = []
    for name, cls in classes:
        methods = {
            item.name for item in cls.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        class_values = {
            target.id
            for item in cls.body
            if isinstance(item, (ast.Assign, ast.AnnAssign))
            for target in (item.targets if isinstance(item, ast.Assign) else [item.target])
            if isinstance(target, ast.Name)
        }
        bases = {
            base.id if isinstance(base, ast.Name) else base.attr
            for base in cls.bases if isinstance(base, (ast.Name, ast.Attribute))
        }

        if requested in ("singleton", "all"):
            has_instance_state = any("instance" in value.lower() for value in class_values)
            has_accessor = "__new__" in methods or "get_instance" in methods or "instance" in methods
            if has_instance_state or has_accessor:
                results.append(
                    f"Singleton candidate {label(name)}: instance_state={has_instance_state}, "
                    f"instance_accessor={has_accessor}."
                )

        if requested in ("factory", "all"):
            factory_methods = {
                item.name for item in cls.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                and (item.name.lower() in {"create", "build", "make"}
                     or item.name.lower().startswith(("create_", "build_", "make_")))
            }
            returns_call = any(
                isinstance(child, ast.Return) and isinstance(child.value, ast.Call)
                for item in cls.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                and item.name in factory_methods
                for child in ast.walk(item)
            )
            factory_name = "factory" in cls.name.lower()
            if factory_name or (factory_methods and returns_call):
                results.append(
                    f"Factory candidate {label(name)}: factory_name_or_method={factory_name}, "
                    f"returns_constructed_value={returns_call}."
                )

        if requested in ("observer", "all"):
            observer_methods = {
                "subscribe", "register", "add_observer", "add_listener",
                "notify", "publish", "unsubscribe", "remove_observer",
            }
            found = methods & observer_methods
            if found:
                results.append(f"Observer candidate {label(name)}: methods={', '.join(sorted(found))}.")

        if requested in ("strategy", "all") and bases & {"ABC", "Protocol"}:
            if methods:
                results.append(
                    f"Strategy/interface candidate {label(name)}: base={', '.join(sorted(bases))}, "
                    f"methods={', '.join(sorted(methods))}."
                )

    if requested in ("factory", "all"):
        for name, function in functions:
            if any(word in name.lower() for word in ("create_", "build_", "make_")):
                constructs = any(
                    isinstance(node, ast.Return) and isinstance(node.value, ast.Call)
                    for node in ast.walk(function)
                )
                if constructs:
                    results.append(f"Factory function candidate {label(name)}: returns a constructed value.")

    if not results:
        return f"No obvious {requested} structure was detected. Pattern checks are heuristic, not proof of correctness."
    return "\n".join(results) + "\nPattern checks are heuristic; review the reported structure against the intended design."


def analyze_python_project(project_path: str, pattern: str = "all") -> str:
    root = Path(project_path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        return f"Project folder not found: {root}"

    try:
        files = _python_files(root)
    except ValueError as e:
        return str(e)
    if not files:
        return f"No Python source files found in {root}."

    modules: set[str] = set()
    metadata: dict[Path, tuple[str, bool]] = {}
    for path in files:
        name, is_package = _module_name(path, root)
        if name:
            modules.add(name)
        metadata[path] = (name, is_package)

    graph: dict[str, set[str]] = {}
    parse_errors = []
    large_files = []
    classes: list[tuple[str, ast.ClassDef]] = []
    functions: list[tuple[str, ast.AST]] = []
    total_lines = 0

    for path in files:
        module, is_package = metadata[path]
        try:
            if path.stat().st_size > _MAX_FILE_BYTES:
                parse_errors.append(f"{path.relative_to(root)}: skipped (>1 MB)")
                continue
            source = path.read_text(encoding="utf-8")
            total_lines += source.count("\n") + bool(source)
            if source.count("\n") > 1000:
                large_files.append((str(path.relative_to(root)), source.count("\n") + 1))
            tree = ast.parse(source, filename=str(path))
            classes.extend((f"{path.relative_to(root)}:{node.name}", node)
                           for node in ast.walk(tree) if isinstance(node, ast.ClassDef))
            functions.extend((f"{path.relative_to(root)}:{node.name}", node)
                             for node in ast.walk(tree)
                             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))
            if module:
                graph[module] = _local_imports(tree, module, is_package, modules)
        except (OSError, UnicodeDecodeError, SyntaxError) as e:
            parse_errors.append(f"{path.relative_to(root)}: {e}")

    cycles = _cycles(graph)
    edges = sum(len(targets) for targets in graph.values())
    incoming = Counter(target for targets in graph.values() for target in targets)
    package_edges = Counter(
        (source.split(".", 1)[0], target.split(".", 1)[0])
        for source, targets in graph.items()
        for target in targets
        if source.split(".", 1)[0] != target.split(".", 1)[0]
    )
    report = [
        f"Python architecture report for {root}",
        f"Files: {len(files)} | modules: {len(graph)} | local import edges: {edges} | lines: {total_lines}",
    ]
    if incoming:
        report.append("Most-imported local modules:")
        report.extend(
            f"  - {name}: {count} inbound imports"
            for name, count in incoming.most_common(10)
        )
    if package_edges:
        report.append("Cross-package dependencies:")
        report.extend(
            f"  - {source} → {target}: {count}"
            for (source, target), count in package_edges.most_common(15)
        )
    if cycles:
        report.append("Circular import groups:")
        report.extend("  - " + " ↔ ".join(group) for group in cycles[:20])
        if len(cycles) > 20:
            report.append(f"  - (+{len(cycles) - 20} more)")
    else:
        report.append("Circular imports: none detected.")
    if large_files:
        report.append("Large modules (>1,000 lines):")
        report.extend(f"  - {name}: {lines} lines" for name, lines in large_files[:20])
    if parse_errors:
        report.append("Files not analyzed:")
        report.extend(f"  - {error}" for error in parse_errors[:20])
    report.append(_pattern_report(classes, functions, pattern))
    report.append("Analysis is local and static; project files are not executed or uploaded.")
    return "\n".join(report)


def architecture_validator(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    path = str(params.get("path", "")).strip()
    if not path:
        return "Provide the project folder path to analyze."
    pattern = str(params.get("pattern", "all")).strip().lower()
    return analyze_python_project(path, pattern)


TOOL = {
    "name": "architecture_validator",
    "description": (
        "Analyze a Python project locally without executing or uploading its source. "
        "Reports module counts, local import cycles, very large modules, parse errors, "
        "and heuristic evidence for Singleton, Factory, Observer, and Strategy patterns."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "path": {"type": "STRING", "description": "Absolute path to the Python project folder"},
            "pattern": {
                "type": "STRING",
                "description": "singleton | factory | observer | strategy | all (default: all)",
            },
        },
        "required": ["path"],
    },
    "handler": architecture_validator,
}
