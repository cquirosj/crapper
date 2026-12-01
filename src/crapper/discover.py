"""Find source files and decide which language each one is written in."""

import os
from pathlib import Path

EXTENSIONS = {
    ".clj": "clojure",
    ".cljc": "clojure",
    ".cljs": "clojure",
    ".bb": "clojure",
    ".java": "java",
    ".go": "go",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".js": "typescript",
    ".jsx": "typescript",
    ".mjs": "typescript",
    ".cjs": "typescript",
    ".rs": "rust",
    ".py": "python",
    ".swift": "swift",
    ".cs": "csharp",
}

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".idea",
    ".venv",
    "venv",
    "node_modules",
    "vendor",
    "target",
    "dist",
    "build",
    "out",
    "coverage",
    ".metrics",
    "testdata",
    "__pycache__",
    ".clj-kondo",
    ".build",
    ".swiftpm",
    "DerivedData",
}

TEST_DIRS = {"test", "tests", "spec", "specs", "__tests__"}

GO_TEST_SUFFIX = "_test.go"
CLOJURE_TEST_SUFFIXES = ("_test.clj", "_test.cljc", "_test.cljs", "_test.bb")
JS_TEST_SUFFIXES = (
    ".test.ts",
    ".spec.ts",
    ".test.tsx",
    ".spec.tsx",
    ".test.mts",
    ".spec.mts",
    ".test.cts",
    ".spec.cts",
    ".test.js",
    ".spec.js",
    ".test.jsx",
    ".spec.jsx",
    ".test.mjs",
    ".spec.mjs",
    ".test.cjs",
    ".spec.cjs",
)


# C# build output and generated code are not sources.
CSHARP_GENERATED_DIRS = {"bin", "obj", "Migrations"}
CSHARP_GENERATED_SUFFIXES = (".g.cs", ".g.i.cs", ".Designer.cs", ".designer.cs", "AssemblyInfo.cs")
# A test project is named `Acme.Domain.Tests`, `Acme.UnitTests`, `Acme.Specs`, ...
CSHARP_TEST_SUFFIXES = ("Tests", "Test", "Specs", "Spec")


def _csharp_generated(file_path: Path) -> bool:
    if file_path.name.endswith(CSHARP_GENERATED_SUFFIXES):
        return True
    return any(part in CSHARP_GENERATED_DIRS for part in file_path.parts[:-1])


def language_of(path: str | Path) -> str | None:
    file_path = Path(path)
    name = file_path.name
    if name.endswith(".d.ts"):
        return None
    if file_path.suffix == ".cs" and _csharp_generated(file_path):
        return None
    return EXTENSIONS.get(file_path.suffix)


def _swift_test(file_path: Path) -> bool:
    """XCTest and Swift Testing keep tests in `Tests/` or a `*Tests` target."""

    if file_path.suffix != ".swift":
        return False
    if file_path.name.endswith("Tests.swift"):
        return True
    return any(part.endswith("Tests") for part in file_path.parts)


def _csharp_test(file_path: Path) -> bool:
    """A file in a test project, or a file named `*Tests.cs`."""

    if file_path.suffix != ".cs":
        return False
    if file_path.stem.endswith(CSHARP_TEST_SUFFIXES):
        return True
    return any(
        token.endswith(CSHARP_TEST_SUFFIXES)
        for part in file_path.parts[:-1]
        for token in part.split(".")
    )


def _named_test(file_path: Path) -> bool:
    name = file_path.name
    if name.endswith((GO_TEST_SUFFIX, *CLOJURE_TEST_SUFFIXES, *JS_TEST_SUFFIXES)):
        return True
    if name == "conftest.py":
        return True
    return name.endswith("_test.py") or (name.startswith("test_") and name.endswith(".py"))


def _in_test_dir(file_path: Path) -> bool:
    return any(part in TEST_DIRS for part in file_path.parts)


_TEST_CHECKS = (_named_test, _swift_test, _csharp_test, _in_test_dir)


def is_test_file(path: str | Path) -> bool:
    file_path = Path(path)
    return any(check(file_path) for check in _TEST_CHECKS)


def _walk(root: Path) -> list[Path]:
    if not root.exists():
        return []
    if root.is_file():
        return [root]
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name for name in dirnames if name not in SKIP_DIRS and name not in TEST_DIRS
        ]
        for name in filenames:
            path = Path(dirpath) / name
            if language_of(path) is None or is_test_file(path):
                continue
            found.append(path)
    return found


def iter_source_files(roots: list[Path]) -> list[Path]:
    files: set[Path] = set()
    for root in roots:
        for path in _walk(root):
            files.add(path.resolve())
    return sorted(files, key=lambda path: path.as_posix())
