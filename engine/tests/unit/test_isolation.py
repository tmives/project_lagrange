"""Architecture rules that are cheap to enforce mechanically."""

import ast
from pathlib import Path

import fluxlab_engine
from fluxlab_engine.assumptions import ASSUMPTIONS, reduced_accuracy_fraction
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND

SRC = Path(fluxlab_engine.__file__).parent


def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_only_the_adapter_imports_magpylib():
    offenders = [p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py") if "magpylib" in _imports(p)]
    assert offenders == ["fields/magpylib_kernel.py"]


def test_engine_imports_nothing_from_the_web_stack_and_does_no_io():
    allowed = {"fluxlab_engine", "numpy", "scipy", "magpylib", "__future__", "dataclasses", "collections",
               "typing", "hashlib", "threading", "math", "enum", "functools", "time", "multiprocessing"}
    for path in SRC.rglob("*.py"):
        extra = _imports(path) - allowed
        assert not extra, f"{path.relative_to(SRC)} imports {sorted(extra)}"


def test_reference_closed_forms_are_not_used_by_field_evaluation():
    for path in (SRC / "fields").glob("*.py"):
        assert "reference" not in path.read_text()


def test_default_backend_satisfies_the_protocol():
    assert isinstance(DEFAULT_BACKEND, FieldBackend)


def test_assumptions_and_flag_fraction():
    assert [a.id for a in ASSUMPTIONS] == ["A1", "A2", "A3", "A4", "A5"]
    assert abs(reduced_accuracy_fraction() - 0.054) < 5e-4
