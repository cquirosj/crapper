"""C# coverage: `dotnet test` with coverlet's LCOV output.

The tests run once per solution: the nearest `.slnx` or `.sln` above each
source file, `.sln` first when a directory has both (SDKs before 9.0.200
cannot read `.slnx`). With no solution, each
test project (`*.Tests.csproj` and the like) runs on its own. coverlet writes
one `coverage.info` per test project; those are merged into
`target/coverage/csharp/lcov.info`, summing hits, so a file two test projects
exercise keeps both projects' hits.

The test projects need the `coverlet.collector` package, which the xUnit,
NUnit, and MSTest templates already reference.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from crapper import runners
from crapper.discover import SKIP_DIRS, is_test_file

FORMAT_LCOV = "DataCollectionRunSettings.DataCollectors.DataCollector.Configuration.Format=lcov"
_SOLUTIONS = ("*.sln", "*.slnx")


def _solution_in(directory: Path) -> Path | None:
    for pattern in _SOLUTIONS:
        found = sorted(directory.glob(pattern))
        if found:
            return found[0]
    return None


def _nearest_solution(file: Path, root: Path) -> Path | None:
    current = file.parent
    while True:
        solution = _solution_in(current)
        if solution is not None:
            return solution
        if current == root or current.parent == current:
            return None
        current = current.parent


def _test_projects(root: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [n for n in dirnames if n not in SKIP_DIRS and n not in {"bin", "obj"}]
        for name in filenames:
            path = Path(dirpath) / name
            if name.endswith(".csproj") and is_test_file(path.with_suffix(".cs")):
                found.append(path)
    return sorted(found)


def test_targets(root: Path, files: list[Path]) -> list[Path]:
    """Solutions that hold the C# sources, else the test projects under root."""

    root = root.resolve()
    solutions: set[Path] = set()
    for file in files:
        if Path(file).suffix == ".cs":
            solution = _nearest_solution(Path(file).resolve(), root)
            if solution is not None:
                solutions.add(solution)
    if solutions:
        return sorted(solutions)
    return _test_projects(root)


def test_command(target: Path, raw: Path) -> list[str]:
    return [
        "dotnet",
        "test",
        str(target),
        "--collect",
        "XPlat Code Coverage",
        "--results-directory",
        str(raw),
        "--",
        FORMAT_LCOV,
    ]


def _hits(text: str) -> int:
    return int(text) if text.isdigit() else 0


def _read_record(record: dict, line: str) -> None:
    kind, _, value = line.partition(":")
    if kind == "DA":
        number, hits = value.split(",")[:2]
        record["DA"][int(number)] = record["DA"].get(int(number), 0) + _hits(hits)
    elif kind == "BRDA":
        number, block, branch, taken = value.split(",")
        key = (int(number), block, branch)
        record["BRDA"][key] = record["BRDA"].get(key, 0) + _hits(taken)


def merge_lcov(texts: list[str]) -> str:
    """One LCOV text from several, summing line and branch hits per file."""

    files: dict[str, dict] = {}
    for text in texts:
        record = None
        for raw in text.splitlines():
            line = raw.strip()
            if line.startswith("SF:"):
                record = files.setdefault(line[3:], {"DA": {}, "BRDA": {}})
            elif line == "end_of_record":
                record = None
            elif record is not None:
                _read_record(record, line)
    out: list[str] = []
    for name, record in files.items():
        out.append(f"SF:{name}")
        out.extend(f"DA:{number},{hits}" for number, hits in sorted(record["DA"].items()))
        out.extend(
            f"BRDA:{number},{block},{branch},{hits}"
            for (number, block, branch), hits in sorted(record["BRDA"].items())
        )
        out.append("end_of_record")
    return "\n".join(out) + "\n" if out else ""


def _no_report(failed: bool) -> None:
    if failed:
        runners._warn("dotnet test failed and wrote no coverage. C# coverage will score 0%.")
        return
    runners._warn(
        "dotnet test wrote no coverlet report. Add the coverlet.collector package "
        "to the test projects. C# coverage will score 0%."
    )


def cover_csharp(root: Path, files: list[Path]) -> None:
    targets = test_targets(root, files)
    if not targets:
        runners._warn("No .sln, .slnx, or test project; skipping C# coverage.")
        return
    report = root / "target" / "coverage" / "csharp" / "lcov.info"
    raw = report.parent / "raw"
    runners._prepare_report(report)
    failed = False
    for target in targets:
        code = runners.run_shell(test_command(target, raw), target.parent)
        if code != 0:
            failed = True
            runners._warn(f"C# tests exited {code} for {target}. Coverage was still read.")
    texts = [path.read_text(encoding="utf-8", errors="replace") for path in sorted(raw.rglob("coverage.info"))]
    shutil.rmtree(raw, ignore_errors=True)
    if not texts:
        _no_report(failed)
        return
    report.write_text(merge_lcov(texts), encoding="utf-8")
