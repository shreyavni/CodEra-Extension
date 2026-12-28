import json
import logging
from functools import lru_cache
from pathlib import Path

from rag_engine import chunk_code
from tree_sitter import Parser

try:
    from tree_sitter_language_pack import Error as TreeSitterPackError
    from tree_sitter_language_pack import get_language

    TREE_SITTER_AVAILABLE = True
except (ImportError, OSError):  # pragma: no cover - depends on host DLL policy
    TREE_SITTER_AVAILABLE = False

    class TreeSitterPackError(RuntimeError):
        """Fallback error type when tree_sitter_language_pack is unavailable."""

    def get_language(language: str):
        raise TreeSitterPackError(
            "tree_sitter_language_pack is unavailable on this machine."
        )

logger = logging.getLogger("codera.code_indexer")

LANGUAGE_BY_EXTENSION = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "c_sharp",
    ".swift": "swift",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".scala": "scala",
    ".sql": "sql",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
}

FUNCTION_NODE_TYPES = {
    "function_definition",
    "function_declaration",
    "method_definition",
    "method_declaration",
    "function_item",
    "arrow_function",
    "function_expression",
    "generator_function_declaration",
    "constructor_declaration",
    "method",
    "singleton_method",
    "lambda",
}

CLASS_NODE_TYPES = {
    "class_definition",
    "class_declaration",
    "class_specifier",
    "interface_declaration",
    "struct_specifier",
    "enum_declaration",
    "struct_item",
    "enum_item",
    "impl_item",
    "class",
    "singleton_class",
}

IMPORT_NODE_TYPES = {
    "import_statement",
    "import_from_statement",
    "import_declaration",
    "using_directive",
    "use_declaration",
    "package_import",
    "require_call",
    "preproc_include",
    "namespace_use_declaration",
    "use_clause",
}

CALL_NODE_TYPES = {
    "call_expression",
    "call",
    "function_call",
    "function_call_expression",
    "invocation_expression",
    "method_invocation",
}

# tree-sitter-language-pack can raise DynamicLoadError (subclass of Error, not RuntimeError)
# on machines where a language DLL cannot be loaded. Treat every parser failure as "fallback".
PARSER_ERRORS = (TreeSitterPackError, RuntimeError, OSError)


def _node_text(node, source: bytes) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _node_name(node, source: bytes) -> str:
    name_node = node.child_by_field_name("name")
    if name_node is not None:
        return _node_text(name_node, source)

    # JS/TS: `const foo = () => {}` -> arrow_function has no name field.
    parent = getattr(node, "parent", None)
    if parent is not None and parent.type in {
        "variable_declarator",
        "assignment_expression",
        "pair",
    }:
        parent_name = parent.child_by_field_name("name") or parent.child_by_field_name("key")
        if parent_name is not None:
            return _node_text(parent_name, source)

    for child in node.named_children:
        if child.type in {"identifier", "type_identifier", "property_identifier"}:
            return _node_text(child, source)
    return node.type


def _walk(node):
    yield node
    for child in node.children:
        yield from _walk(child)


def _call_name(node, source: bytes) -> str:
    function_node = node.child_by_field_name("function")
    if function_node is None:
        function_node = node.child_by_field_name("callee")
    if function_node is None:
        function_node = next(
            (child for child in node.named_children if child.type != "arguments"),
            None,
        )
    if function_node is None:
        return ""

    text = _node_text(function_node, source).strip()
    if text.startswith(("self.", "this.", "super.")):
        text = text.split(".", 1)[1]
    return text.split(".")[-1]


def _extract_dependencies(function_node, source: bytes) -> list[str]:
    calls = []
    for node in _walk(function_node):
        if node.type in CALL_NODE_TYPES:
            call_name = _call_name(node, source)
            if call_name and call_name not in calls:
                calls.append(call_name)
    return calls


def _build_document(
    filename: str,
    kind: str,
    symbol: str,
    code: str,
    imports: list[str],
    calls: list[str],
) -> str:
    lines = [
        f"File: {filename}",
        f"Kind: {kind}",
        f"Symbol: {symbol}",
    ]
    if imports:
        lines.append("Imports:\n" + "\n".join(imports))
    if calls:
        lines.append("Calls:\n" + "\n".join(calls))
    lines.append("Code:\n" + code)
    return "\n".join(lines)


@lru_cache(maxsize=32)
def _get_parser(language: str):
    return Parser(get_language(language))


def _parse(filename: str, content: str):
    """Returns (tree, source) or (None, None) when the language/parser is unavailable."""
    extension = Path(filename).suffix.lower()
    language = LANGUAGE_BY_EXTENSION.get(extension)
    if not language:
        return None, None

    source = content.encode("utf-8")
    try:
        parser = _get_parser(language)
        tree = parser.parse(source)
    except PARSER_ERRORS as exc:
        logger.warning("Could not parse %s with Tree-sitter (%s)", filename, exc)
        return None, None
    except Exception as exc:  # noqa: BLE001 - never let an optional parser crash a review
        logger.warning("Unexpected Tree-sitter failure for %s: %s", filename, exc)
        return None, None
    return tree, source


def has_syntax_errors(filename: str, content: str) -> bool | None:
    """AST syntax check for non-Python files.

    Returns True when Tree-sitter reports ERROR/MISSING nodes, False when the file parses
    cleanly, and None when no parser is available for this language on this machine.
    """
    tree, _ = _parse(filename, content)
    if tree is None:
        return None
    return bool(tree.root_node.has_error)


def extract_ast_chunks(filename: str, content: str) -> list[dict]:
    """Extracts function/class/import chunks with AST-derived dependencies."""
    tree, source = _parse(filename, content)
    if tree is None:
        return []

    nodes = list(_walk(tree.root_node))
    imports = [
        _node_text(node, source).strip()
        for node in nodes
        if node.is_named and node.type in IMPORT_NODE_TYPES
    ]
    chunks = []

    for node in nodes:
        # Anonymous keyword tokens (e.g. Python's "lambda" keyword) share type names with
        # real AST nodes; only named nodes represent actual functions/classes/imports.
        if not node.is_named or node.type not in FUNCTION_NODE_TYPES | CLASS_NODE_TYPES:
            continue
        kind = "function" if node.type in FUNCTION_NODE_TYPES else "class"
        symbol = _node_name(node, source)
        calls = _extract_dependencies(node, source)
        code = _node_text(node, source)
        document = _build_document(
            filename,
            kind,
            symbol,
            code,
            imports,
            calls,
        )
        chunks.append(
            {
                "id": (
                    f"{filename}:{kind}:{symbol}:{node.start_point[0] + 1}:{node.start_point[1]}:"
                    f"{node.end_point[0] + 1}:{node.end_point[1]}"
                ),
                "document": document,
                "metadata": {
                    "path": filename,
                    "kind": kind,
                    "symbol": symbol,
                    "start_line": node.start_point[0] + 1,
                    "end_line": node.end_point[0] + 1,
                    "calls": json.dumps(calls),
                    "imports": json.dumps(imports),
                },
            }
        )

    for node in nodes:
        if not node.is_named or node.type not in IMPORT_NODE_TYPES:
            continue
        code = _node_text(node, source)
        chunks.append(
            {
                "id": (
                    f"{filename}:import:{node.start_point[0] + 1}:{node.start_point[1]}:"
                    f"{node.end_point[0] + 1}:{node.end_point[1]}"
                ),
                "document": _build_document(
                    filename,
                    "import",
                    code.splitlines()[0],
                    code,
                    [],
                    [],
                ),
                "metadata": {
                    "path": filename,
                    "kind": "import",
                    "symbol": code.splitlines()[0],
                    "start_line": node.start_point[0] + 1,
                    "end_line": node.end_point[0] + 1,
                    "calls": "[]",
                    "imports": json.dumps([code]),
                },
            }
        )

    return chunks


def extract_index_chunks(filename: str, content: str) -> list[dict]:
    """Uses AST chunks when available and falls back to character chunks."""
    chunks = extract_ast_chunks(filename, content)
    if chunks:
        return chunks

    return [
        {
            "id": f"{filename}:chunk:{index}",
            "document": chunk,
            "metadata": {
                "path": filename,
                "kind": "fallback",
                "symbol": "",
                "start_line": 0,
                "end_line": 0,
                "calls": "[]",
                "imports": "[]",
            },
        }
        for index, chunk in enumerate(chunk_code(filename, content))
    ]
