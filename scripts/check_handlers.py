#!/usr/bin/env python3
"""
GTK signal handler & widget reference validator for fungus-launcher.

Walks each file's AST and verifies that:
  1. Every ``self.<attr>.connect("<signal>", self.<handler>)`` names a handler
     that exists — as a method on a class in the project (including inherited
     ones), a module-level function, or an assigned attribute.
  2. Every widget attribute used in ``connect()`` is assigned somewhere.
  3. Every ``self.<handler>`` handed straight to a scheduler
     (``GLib.idle_add`` / ``timeout_add`` / ``io_add_watch`` / ``child_watch_add``
     / ``dispatcher.submit``) exists, for project-style names (``on_*`` or
     ``_*``).  Names that could be a real GTK method are skipped: this script
     does not import ``gi``, so it cannot see the base-class API.

The extraction used to be a single regex over raw lines, which missed lambdas,
``connect_after``/``connect_object``, and every scheduler call — so it passed
trivially (CLEANUP.md 4.9).

Usage: python3 scripts/check_handlers.py

Exit code 0 = clean, 1 = issues found.
"""

import ast
import logging
import sys
from pathlib import Path

logging.basicConfig(
    format="[%(name)s] %(levelname)s %(message)s",
    level=logging.INFO,
    stream=sys.stderr,
)


# ---------------------------------------------------------------------------
# AST-based class / method extraction (with inheritance resolution)
# ---------------------------------------------------------------------------

def _get_base_names(node: ast.ClassDef) -> list[str]:
    """Extract simple identifier base class names from a class definition."""
    bases: list[str] = []
    for base in node.bases:
        if isinstance(base, ast.Name):
            bases.append(base.id)
        elif isinstance(base, ast.Attribute):
            # e.g. Gtk.Dialog — grab the final attribute name
            bases.append(base.attr)
    return bases


def _extract_classes(tree: ast.Module):
    """Yield (class_name, set of method names) for all top-level classes."""
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.ClassDef):
            methods = {
                n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            yield node.name, methods


def _collect_inherited_methods(
    class_name: str,
    all_classes: dict[str, set[str]],
    file_classes: dict[str, set[str]],
    class_bases: dict[str, list[str]],
    visited: set[str] | None = None,
) -> set[str]:
    """Collect methods from *class_name* and every ancestor."""
    if visited is None:
        visited = set()
    if class_name in visited:
        return set()
    visited.add(class_name)

    cls_methods = all_classes.get(class_name) or file_classes.get(class_name)
    if cls_methods is None:
        return set()

    result = set(cls_methods)
    for base_name in class_bases.get(class_name, []):
        result |= _collect_inherited_methods(base_name, all_classes, file_classes, class_bases, visited)
    return result


# ---------------------------------------------------------------------------
# AST-based signal / callback extraction
# ---------------------------------------------------------------------------

CONNECT_METHODS = {"connect", "connect_after", "connect_object", "connect_by_func"}

# Calls that take a plain callable rather than a signal handler; a typo in one
# of these used to be invisible to this script (CLEANUP.md 4.9).
CALLBACK_FUNCTIONS = {
    "idle_add", "timeout_add", "timeout_add_seconds", "io_add_watch",
    "child_watch_add", "submit", "run_blocking",
}


def _self_attribute(node: ast.AST) -> str | None:
    """Return ``attr`` for a plain ``self.attr`` expression, else ``None``."""
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
    ):
        return node.attr
    return None


def _find_connect_calls(tree: ast.AST):
    """Return (lineno, widget_attr, signal, handler_attr_or_None) for connects.

    Handles ``self.<widget>.connect("<signal>", self.<handler>, ...)`` and the
    ``connect_after`` / ``connect_object`` / ``connect_by_func`` variants.  A
    lambda or a nested call as the handler yields ``None``: there is no name to
    resolve, which is fine and must not be reported.
    """
    results = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr not in CONNECT_METHODS:
            continue
        widget_attr = _self_attribute(func.value)
        if widget_attr is None:
            continue
        if not node.args or not (
            isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
        ):
            continue  # dynamic signal name, nothing to check
        handler = _self_attribute(node.args[1]) if len(node.args) >= 2 else None
        results.append((node.lineno, widget_attr, node.args[0].value, handler))
    return results


def _find_callback_references(tree: ast.AST):
    """Return (lineno, attr) for ``self.<attr>`` passed straight to a scheduler.

    Catches ``GLib.idle_add(self.typo)`` and ``dispatcher.submit(self.typo)``,
    which the regex version never looked at.
    """
    results = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else (
            func.id if isinstance(func, ast.Name) else None
        )
        if name not in CALLBACK_FUNCTIONS:
            continue
        for arg in node.args:
            attr = _self_attribute(arg)
            if attr is not None:
                results.append((node.lineno, attr))
    return results


def _find_widget_assignments(tree: ast.AST) -> set[str]:
    """Return every ``self.<attr>`` assigned anywhere in the file."""
    assigned: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            if isinstance(node.value, ast.Name) and node.value.id == "self":
                assigned.add(node.attr)
    return assigned


# ---------------------------------------------------------------------------
# Main validation logic
# ---------------------------------------------------------------------------

def validate_file(filepath: Path, all_classes: dict[str, set[str]],
                  file_widgets: dict[Path, set[str]],
                  all_known_methods: set[str]) -> list[str]:
    """Validate a single Python source file. Return list of error strings."""
    errors = []
    try:
        source = filepath.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return [f"{filepath}: cannot read — {exc}"]

    try:
        tree = ast.parse(source, filename=str(filepath))
    except SyntaxError as exc:
        return [f"{filepath}: syntax error — {exc}"]

    connect_calls = _find_connect_calls(tree)
    callback_refs = _find_callback_references(tree)
    if not connect_calls and not callback_refs:
        return errors

    assigned_widgets = file_widgets.get(filepath, set())

    file_classes: dict[str, set[str]] = {}
    class_bases: dict[str, list[str]] = {}
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.ClassDef):
            methods = {
                n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            file_classes[node.name] = methods
            class_bases[node.name] = _get_base_names(node)

    def handler_exists(name: str) -> bool:
        if name in global_funcs or name in assigned_widgets:
            return True
        for cls_name in file_classes:
            if name in _collect_inherited_methods(cls_name, all_classes, file_classes, class_bases):
                return True
        return name in all_known_methods

    global_funcs = {
        n.name for n in ast.iter_child_nodes(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    for lineno, widget_attr, signal, handler_method in connect_calls:
        if handler_method is None:
            # lambda / partial / bound method of another object: no name to check
            if widget_attr and widget_attr not in assigned_widgets:
                errors.append(
                    f"{filepath}:{lineno}: WIDGET — 'self.{widget_attr}' is used in "
                    f"connect() but never assigned (no 'self.{widget_attr} = ...' found)"
                )
            continue

        if handler_exists(handler_method):
            found_handler = True
        else:
            found_handler = False

        if not found_handler:
            errors.append(
                f"{filepath}:{lineno}: CONNECT — signal '{signal}' references "
                f"handler 'self.{handler_method}' which is not defined as a method "
                f"in any class (file scope has methods: {', '.join(sorted(global_funcs))})"
            )

        # Check: does the widget attribute get assigned somewhere?
        if widget_attr and widget_attr not in assigned_widgets:
            errors.append(
                f"{filepath}:{lineno}: WIDGET — 'self.{widget_attr}' is used in "
                f"connect() but never assigned (no 'self.{widget_attr} = ...' found)"
            )

    for lineno, attr in callback_refs:
        # Only project-style handler names are checked.  A scheduler may also be
        # handed a real GTK method (``self.response``, ``self.destroy``), and this
        # script cannot introspect the gi class hierarchy without importing it.
        if not (attr.startswith("on_") or attr.startswith("_")):
            continue
        if not handler_exists(attr):
            errors.append(
                f"{filepath}:{lineno}: CALLBACK — 'self.{attr}' is passed to a "
                "scheduler (idle_add / timeout_add / submit / ...) but is not a "
                "method or attribute defined in this file"
            )

    return errors


def main():
    project_root = Path(__file__).resolve().parent.parent
    py_files = sorted(
        path
        for path in project_root.glob("**/*.py")
        if ".venv" not in path.parts and "__pycache__" not in path.parts
    )

    # Phase 1: Extract all classes & methods across the entire codebase
    all_classes: dict[str, set[str]] = {}
    file_widgets: dict[Path, set[str]] = {}

    for fpath in py_files:
        try:
            source = fpath.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        # Extract classes
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        for cls_name, methods in _extract_classes(tree):
            all_classes.setdefault(cls_name, set()).update(methods)

        # Extract widget assignments
        file_widgets[fpath] = _find_widget_assignments(ast.parse(source))

    # Phase 2: Validate each file
    all_known_methods = {name for methods in all_classes.values() for name in methods}

    all_errors: list[str] = []
    for fpath in py_files:
        errors = validate_file(fpath, all_classes, file_widgets, all_known_methods)
        all_errors.extend(errors)

    if all_errors:
        logging.error("\n".join(all_errors))
        logging.error("--- %d issue(s) found ---", len(all_errors))
        sys.exit(1)
    else:
        logging.info("All connect() handlers and widget references validated successfully.")
        sys.exit(0)


if __name__ == "__main__":
    main()
