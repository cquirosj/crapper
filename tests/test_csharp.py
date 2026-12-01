from pathlib import Path

from crapper.analyze import analyze_files
from crapper.coverage import CoverageBundle, parse_lcov
from crapper.discover import is_test_file, iter_source_files, language_of
from crapper.languages.csharp import functions_in_source

FIXTURE = Path(__file__).parent / "fixtures" / "csharp"


def _scores(source: str, path: str = "src/Demo/Sample.cs"):
    return [(f.namespace, f.name, f.complexity) for f in functions_in_source(source, path)]


DECISIONS = """
namespace Demo;

class Sample
{
    int Score(bool a, bool b, int[] values, string? s)
    {
        for (var i = 0; i < values.Length; i++) { }
        foreach (var value in values) { }
        while (a) { a = false; }
        do { b = false; } while (b);
        if (a && b || values.Length > 0) { }
        s ??= "x";
        var n = s?.Length ?? 0;
        try
        {
            return a ? 1 : 0;
        }
        catch (Exception ex) when (ex.Message != "")
        {
            return 2;
        }
    }

    int Switched(int value)
    {
        switch (value)
        {
            case 1:
            case 2 when value > 0:
                return 1;
            default:
                return 2;
        }
    }

    string Arms(int value) => value switch
    {
        0 => "zero",
        > 0 and < 10 or 20 => "small",
        _ => "other",
    };

    int Defaulted() => default(int);
}
"""


def test_counts_each_decision():
    # Score: for, foreach, while, do, if, &&, ||, ??=, ?., ??, ?:, catch, when
    # Switched: case, case, when, default
    # Arms: three arms, and, or
    assert _scores(DECISIONS) == [
        ("Demo.Sample", "Score", 14),
        ("Demo.Sample", "Switched", 5),
        ("Demo.Sample", "Arms", 6),
        ("Demo.Sample", "Defaulted", 1),
    ]


MEMBERS = """
using System;

namespace Acme.Billing
{
    namespace Core
    {
        public abstract class Repo<T> : IRepo<T> where T : class
        {
            public Repo(int size) { if (size > 0) { } }
            ~Repo() { }
            public abstract T Find(int id);
            public Repo<T> Self() => this;
            public int Count { get; set; }
            public int Twice => Count * 2;
            public int Guarded
            {
                get { return Count; }
                set { if (value > 0) { Count = value; } }
            }
            public int this[int i] { get { return i > 0 ? i : 0; } }
            public static Repo<T> operator +(Repo<T> a, Repo<T> b) => a;
            public static implicit operator int(Repo<T> r) => r.Count;

            public class Page
            {
                public int Next() { return 1; }
            }
        }

        public interface IRepo<T>
        {
            T Find(int id);
            int Size() { return 0; }
        }

        public record Money(decimal Amount)
        {
            public Money Add(Money other) => new(Amount + other.Amount);
        }

        public record struct Point(int X, int Y);

        public struct Cursor
        {
            public void Move() { }
        }
    }
}
"""


def test_names_members_by_namespace_and_type():
    assert _scores(MEMBERS) == [
        ("Acme.Billing.Core.Repo", "Repo", 2),
        ("Acme.Billing.Core.Repo", "~Repo", 1),
        ("Acme.Billing.Core.Repo", "Self", 1),
        ("Acme.Billing.Core.Repo", "Twice", 1),
        ("Acme.Billing.Core.Repo", "Guarded", 2),
        ("Acme.Billing.Core.Repo", "this", 2),
        ("Acme.Billing.Core.Repo", "operator +", 1),
        ("Acme.Billing.Core.Repo", "implicit operator int", 1),
        ("Acme.Billing.Core.Repo.Page", "Next", 1),
        ("Acme.Billing.Core.IRepo", "Size", 1),
        ("Acme.Billing.Core.Money", "Add", 1),
        ("Acme.Billing.Core.Cursor", "Move", 1),
    ]


def test_lambdas_and_local_functions_stay_inside_their_member():
    source = """
    namespace Demo;
    class Handler
    {
        int Run(int[] xs)
        {
            int Clamp(int x) => x > 9 ? 9 : x;
            return xs.Where(x => x > 0 && x < 5).Select(Clamp).Sum();
        }
    }
    """
    # 1 + the local function's ?: + the lambda's &&
    assert _scores(source) == [("Demo.Handler", "Run", 3)]


def test_a_type_outside_any_namespace_is_its_own_namespace():
    assert _scores("class Plain { void Go() { } }") == [("Plain", "Go", 1)]


def test_top_level_statements_are_one_entry_in_program():
    source = """using Demo;
var app = Builder.Create();
if (args.Length > 0) Console.WriteLine(args[0]);
app.MapGet("/", () => app.Ready ? "up" : "down");
app.Run();

class Helper { int Help() => 1; }
"""
    functions = functions_in_source(source, "src/Api/Program.cs")
    assert [(f.namespace, f.name, f.complexity, f.start_line, f.end_line) for f in functions] == [
        ("Program", "Main", 3, 2, 5),
        ("Helper", "Help", 1, 7, 7),
    ]


def test_records_spans_for_mutator():
    source = "namespace Demo;\nclass A\n{\n    int B()\n    {\n        return 1;\n    }\n}\n"
    (function,) = functions_in_source(source, "src/Demo/A.cs")
    assert (function.start_line, function.end_line) == (4, 7)
    assert source.encode()[function.start_byte : function.end_byte].startswith(b"int B()")
    assert function.language == "csharp"


def test_cs_files_are_csharp_and_generated_files_are_not_sources():
    assert language_of("src/Acme/Invoice.cs") == "csharp"
    assert language_of("src/Acme/obj/Debug/net10.0/Acme.AssemblyInfo.cs") is None
    assert language_of("src/Acme/bin/Debug/Thing.cs") is None
    assert language_of("src/Acme/Form1.Designer.cs") is None
    assert language_of("src/Acme/Generated.g.cs") is None
    assert language_of("src/Acme/View.g.i.cs") is None
    assert language_of("src/Acme/Data/Migrations/20240101_Init.cs") is None


def test_test_projects_are_test_code():
    assert is_test_file("tests/Acme.Domain.Tests/InvoiceTests.cs")
    assert is_test_file("src/Acme.Domain.UnitTests/Invoice.cs")
    assert is_test_file("Acme.IntegrationTests/Api.cs")
    assert is_test_file("src/Acme.Specs/InvoiceSpec.cs")
    assert is_test_file("src/Acme.Domain/InvoiceTests.cs")
    assert not is_test_file("src/Acme.Domain/Billing/Invoice.cs")
    assert not is_test_file("src/Acme.Testing.Tools/Fakes.cs")


def test_walk_skips_test_projects_and_build_output(tmp_path):
    for relative in (
        "src/Acme.Domain/Invoice.cs",
        "src/Acme.Domain/obj/Debug/net10.0/Acme.Domain.AssemblyInfo.cs",
        "src/Acme.Domain/bin/Debug/net10.0/Leftover.cs",
        "tests/Acme.Domain.Tests/InvoiceTests.cs",
        "Acme.Api.Tests/ApiTests.cs",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("class X { }\n", encoding="utf-8")
    found = [p.relative_to(tmp_path.resolve()).as_posix() for p in iter_source_files([tmp_path])]
    assert found == ["src/Acme.Domain/Invoice.cs"]


def test_coverlet_lcov_scores_each_member():
    bundle = CoverageBundle(lcov=parse_lcov((FIXTURE / "coverage.info").read_text()))
    entries = analyze_files(
        [FIXTURE / "src/Acme.Domain/Billing/Invoice.cs"], FIXTURE, bundle
    )
    by_name = {entry.name: entry for entry in entries}
    assert set(by_name) == {"Invoice", "Total", "Size", "Untested", "IsCredit"}
    assert {entry.namespace for entry in entries} == {
        "Acme.Domain.Billing.Invoice",
        "Acme.Domain.Billing.Invoice.Line",
    }
    assert by_name["Untested"].coverage == 0.0
    assert by_name["IsCredit"].coverage == 0.0
    assert by_name["Total"].coverage > 50.0
    assert 0.0 < by_name["Size"].coverage < 100.0
    assert by_name["Total"].complexity == 4
    assert by_name["Size"].complexity == 4
    assert by_name["Untested"].complexity == 3


# --- coverage runner -------------------------------------------------------

from crapper import dotnet
from crapper.runners import run_coverage


def _write(root: Path, relative: str, text: str = "") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


LCOV_A = """SF:/ci/src/Acme/Invoice.cs
DA:3,1
DA:4,0
BRDA:4,0,0,0
BRDA:4,0,1,1
end_of_record
"""
LCOV_B = """SF:/ci/src/Acme/Invoice.cs
DA:3,0
DA:4,2
BRDA:4,0,0,3
BRDA:4,0,1,-
end_of_record
SF:/ci/src/Acme/Other.cs
DA:1,0
end_of_record
"""


def test_reports_from_several_test_projects_merge_by_summing_hits():
    merged = parse_lcov(dotnet.merge_lcov([LCOV_A, LCOV_B]))
    invoice = merged["/ci/src/Acme/Invoice.cs"]
    assert invoice[3] == (1, 1) and invoice[4] == (1, 1)
    assert invoice.branches[4] == (2, 2)
    assert merged["/ci/src/Acme/Other.cs"][1] == (0, 1)


def test_the_nearest_solution_is_tested(tmp_path):
    _write(tmp_path, "Acme.sln")
    _write(tmp_path, "Acme.slnx")
    _write(tmp_path, "tools/Gen/Gen.slnx")
    files = [
        _write(tmp_path, "src/Acme.Domain/Invoice.cs"),
        _write(tmp_path, "src/Acme.Api/Program.cs"),
        _write(tmp_path, "tools/Gen/Gen.cs"),
    ]
    # .sln first: SDKs before 9.0.200 cannot read .slnx.
    assert dotnet.test_targets(tmp_path, files) == [
        tmp_path / "Acme.sln",
        tmp_path / "tools/Gen/Gen.slnx",
    ]


def test_without_a_solution_the_test_projects_are_tested(tmp_path):
    _write(tmp_path, "src/Acme.Domain/Acme.Domain.csproj")
    _write(tmp_path, "tests/Acme.Domain.Tests/Acme.Domain.Tests.csproj")
    _write(tmp_path, "tests/Acme.Domain.Tests/obj/Leftover.csproj")
    files = [_write(tmp_path, "src/Acme.Domain/Invoice.cs")]
    assert dotnet.test_targets(tmp_path, files) == [
        tmp_path / "tests/Acme.Domain.Tests/Acme.Domain.Tests.csproj"
    ]


def test_dotnet_test_collects_lcov_and_writes_one_merged_report(tmp_path, monkeypatch, capsys):
    commands = []

    def shell(command, cwd):
        commands.append((command, cwd))
        raw = Path(command[command.index("--results-directory") + 1])
        _write(raw, "run1/coverage.info", LCOV_A)
        _write(raw, "run2/coverage.info", LCOV_B)
        return 1

    monkeypatch.setattr("crapper.runners.run_shell", shell)
    _write(tmp_path, "Acme.slnx")
    stale = _write(tmp_path, "target/coverage/csharp/lcov.info", "stale")
    files = [_write(tmp_path, "src/Acme/Invoice.cs", "class Invoice { }\n")]
    run_coverage(tmp_path, files, None)

    (command, cwd), = commands
    assert command[:3] == ["dotnet", "test", str(tmp_path / "Acme.slnx")]
    assert command[command.index("--collect") + 1] == "XPlat Code Coverage"
    assert command[-2:] == ["--", "DataCollectionRunSettings.DataCollectors.DataCollector.Configuration.Format=lcov"]
    assert cwd == tmp_path
    report = parse_lcov(stale.read_text())
    assert report["/ci/src/Acme/Invoice.cs"][3] == (1, 1)
    assert not (tmp_path / "target/coverage/csharp/raw").exists()
    assert "C# tests exited 1" in capsys.readouterr().err


def test_no_coverlet_report_is_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("crapper.runners.run_shell", lambda command, cwd: 0)
    _write(tmp_path, "Acme.sln")
    files = [_write(tmp_path, "src/Acme/Invoice.cs", "class Invoice { }\n")]
    run_coverage(tmp_path, files, None)
    assert "coverlet.collector" in capsys.readouterr().err
    assert not (tmp_path / "target/coverage/csharp/lcov.info").exists()


def test_a_failed_run_with_no_report_is_not_blamed_on_coverlet(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("crapper.runners.run_shell", lambda command, cwd: 1)
    _write(tmp_path, "Acme.sln")
    files = [_write(tmp_path, "src/Acme/Invoice.cs", "class Invoice { }\n")]
    run_coverage(tmp_path, files, None)
    err = capsys.readouterr().err
    assert "dotnet test failed" in err
    assert "coverlet.collector" not in err


def test_no_solution_or_test_project_skips_csharp(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("crapper.runners.run_shell", lambda command, cwd: 0 / 0)
    files = [_write(tmp_path, "src/Acme/Invoice.cs", "class Invoice { }\n")]
    run_coverage(tmp_path, files, None)
    assert "skipping C# coverage" in capsys.readouterr().err
