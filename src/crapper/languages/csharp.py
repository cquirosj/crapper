"""C# members and cyclomatic complexity.

Entries are the members that hold code: methods, constructors, finalizers,
properties and indexers with a body (one entry per property, its accessors
together), and operators. An abstract or interface member with no body, an
auto-property (`{ get; set; }`), and an event are not entries. A local
function or lambda stays inside the member that holds it.

The namespace is the C# namespace plus the type chain (`Ns.Outer.Inner`),
written without generic parameters. Top-level statements are one entry,
`Program.Main`, which is the class the compiler generates for them.

Decisions: `if`, `for`, `foreach`, `while`, `do`, `catch`, a `when` filter or
guard, `?:`, each `case` / `default` label, each switch-expression arm, `&&`,
`||`, `??`, `??=`, `?.`, and each `and` / `or` pattern combinator.
"""

from crapper.languages.treesitter import (
    complexity,
    end_line,
    node_text,
    parse,
    start_line,
)
from crapper.model import Function

_TYPES = {
    "class_declaration",
    "struct_declaration",
    "interface_declaration",
    "record_declaration",
    "record_struct_declaration",
    "enum_declaration",
}
_NAMESPACES = {"namespace_declaration", "file_scoped_namespace_declaration"}
_DECISIONS = {
    "if_statement",
    "for_statement",
    "foreach_statement",
    "while_statement",
    "do_statement",
    "catch_clause",
    "catch_filter_clause",
    "when_clause",
    "conditional_expression",
    "switch_expression_arm",
    "conditional_access_expression",
    "and_pattern",
    "or_pattern",
}
_LOGIC = {"&&", "||", "??", "??="}
_LABELS = {"case", "default"}
_BODIES = {"block", "arrow_expression_clause"}
_NAMED_MEMBERS = {"method_declaration", "constructor_declaration", "property_declaration"}


def _is_decision(node) -> bool:
    if node.type in _DECISIONS:
        return True
    if node.type in _LABELS:
        return node.parent is not None and node.parent.type == "switch_section"
    if node.type in {"binary_expression", "assignment_expression"}:
        return any(child.type in _LOGIC for child in node.children)
    return False


def _skip(node) -> bool:
    return node.type in _TYPES


def _field_text(data: bytes, node, field: str) -> str | None:
    child = node.child_by_field_name(field)
    return None if child is None else node_text(data, child)


def _has_body(node) -> bool:
    if any(child.type in _BODIES for child in node.children):
        return True
    accessors = [c for c in node.children if c.type == "accessor_list"]
    return any(
        child.type in _BODIES
        for accessor_list in accessors
        for accessor in accessor_list.children
        for child in accessor.children
    )


def _operator_name(data: bytes, node) -> str:
    if node.type == "operator_declaration":
        symbol = _field_text(data, node, "operator")
        return f"operator {symbol}"
    kind = "explicit" if any(c.type == "explicit" for c in node.children) else "implicit"
    target = _field_text(data, node, "type")
    return f"{kind} operator {target}"


def _member_name(data: bytes, node) -> str | None:
    if node.type in _NAMED_MEMBERS:
        return _field_text(data, node, "name")
    if node.type == "destructor_declaration":
        return f"~{_field_text(data, node, 'name')}"
    if node.type == "indexer_declaration":
        return "this"
    if node.type in {"operator_declaration", "conversion_operator_declaration"}:
        return _operator_name(data, node)
    return None


def _scope(data: bytes, node) -> list[str]:
    """Namespace segments and type names that enclose `node`, outermost first."""

    names: list[str] = []
    current = node.parent
    while current is not None:
        if current.type in _TYPES or current.type in _NAMESPACES:
            name = _field_text(data, current, "name")
            if name:
                names.append(name)
        current = current.parent
    names.reverse()
    return names


def _file_namespace(data: bytes, root) -> list[str]:
    for child in root.children:
        if child.type == "file_scoped_namespace_declaration":
            name = _field_text(data, child, "name")
            return [name] if name else []
    return []


def _function(node, name: str, namespace: str, path: str, score: int, last=None) -> Function:
    last = last or node
    return Function(
        name=name,
        namespace=namespace,
        complexity=score,
        start_line=start_line(node),
        end_line=end_line(last),
        path=path,
        language="csharp",
        start_byte=node.start_byte,
        end_byte=last.end_byte,
    )


def _top_level(root, path: str) -> list[Function]:
    statements = [child for child in root.children if child.type == "global_statement"]
    if not statements:
        return []
    score = 1 + sum(complexity(s, _is_decision, _skip) - 1 for s in statements)
    return [_function(statements[0], "Main", "Program", path, score, statements[-1])]


def _member(data: bytes, node, prefix: list[str], path: str) -> Function | None:
    name = _member_name(data, node)
    if name is None or not _has_body(node):
        return None
    namespace = ".".join(prefix + _scope(data, node))
    return _function(node, name, namespace, path, complexity(node, _is_decision, _skip))


def functions_in_source(
    source: str, path: str, project_root: str | None = None
) -> list[Function]:
    del project_root
    data, tree = parse(source, "csharp")
    prefix = _file_namespace(data, tree.root_node)
    found = _top_level(tree.root_node, path)
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type == "declaration_list" or node.type == "compilation_unit" or node.type in _NAMESPACES or node.type in _TYPES:
            stack.extend(reversed(node.children))
            continue
        function = _member(data, node, prefix, path)
        if function is not None:
            found.append(function)
    return found
