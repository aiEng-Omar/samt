"""Which files get a symbol outline, and how each language's is read.

One rule for every language: walk the top level of a file, record each named
declaration, and for a container (a class, a Rust `impl`, a `namespace`) record
its direct members once more. Two levels, never deeper — the same `tree.body`
rule the Python outline has always used, so the outline has one shape whatever
the language.

What is recorded is not the name but the *head*: the file's own words from where
the declaration starts to where its name ends — `export function login`,
`func (s *Server) Start`, `pub fn new`, `impl Display for Point`. A head is a
slice of the source, so it is a substring of the file by construction, which is
the whole contract: the proposer copies a head into `contains` evidence and the
verifier looks for it with a plain `in`. Python is the one language that
synthesises its head (`def load`, exactly as before this module existed); every
head, Python's included, passes the same `head in source` guard before it is
returned, so the guarantee is checked, not assumed.

Python is parsed with `ast`. The others use tree-sitter grammars shipped as
small binary wheels; they are imported lazily, per language, on the first file
that needs one, and a grammar that cannot be loaded makes that language
*unavailable* for the run — reported by `unavailable`, so the snapshot can say
so in a note — rather than an error. Not being able to look is never allowed to
read as "nothing is there".

Adding a language is one `Language` entry below (its extensions and its node
table; a namespace node that must not spend a level is one more word in it)
plus the grammar wheel in `pyproject.toml`, a row of declaring words in
`models.HEAD_KEYWORDS` and a row of comment prefixes in `reads.COMMENTS` --
three closed tables a test pins to the same extensions. Nothing else changes.

No LLM anywhere in this module: it reads text and returns names.
"""

import ast
import functools
import importlib
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from samt.models import Symbol

Kind = Literal["function", "class", "method", "type"]


@dataclass(frozen=True)
class Grammar:
    """A tree-sitter grammar and the node types in it that define names.

    `definitions` maps a node type to the kind it records and the field that
    holds its name. `containers` are the definition types whose `body` field's
    children are recorded as members. `wrappers` are descended into without
    being recorded themselves (`export_statement`, `declare ...`, a Go
    `type (...)` group), and the head of anything found inside starts at the
    wrapper — `export function login`, not `function login`. `valued` are
    the definition types that only count when their `value` field is a
    function: a `const` holding an arrow function is a function, a `const`
    holding a number is a constant, and constants are not outlined in any
    language. `receiver` names the field whose first type identifier is the
    owner of a method declared outside its type (Go). `namespaces` are the
    definition types that are recorded *and* do not spend a level: a Ruby
    `module`, a C# or PHP block `namespace` wraps a whole file's classes, and
    under the two-level rule alone every method inside would be three deep
    and dropped, so what a namespace holds is collected at the level the
    namespace sits on. `bodies` names the child node types that hold a
    container's members where the grammar gives the body no field name
    (Kotlin).
    """

    module: str
    attribute: str
    definitions: dict[str, tuple[Kind, str]]
    containers: frozenset[str] = frozenset()
    wrappers: frozenset[str] = frozenset()
    valued: frozenset[str] = frozenset()
    receiver: str | None = None
    namespaces: frozenset[str] = frozenset()
    bodies: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Language:
    """One language Samt outlines: its file extensions and how to read them.

    `grammar` is None for Python, which uses the standard library's `ast`.
    """

    name: str
    extensions: tuple[str, ...]
    grammar: Grammar | None = None


# Value node types that make a `const x = ...` a function definition.
_FUNCTION_VALUES = frozenset({"arrow_function", "function_expression", "generator_function"})

# Name nodes that are not a name: computed keys, string keys, destructuring.
_NOT_A_NAME = frozenset(
    {"computed_property_name", "string", "number", "array_pattern", "object_pattern", "metavariable"}
)

_JAVASCRIPT_DEFINITIONS: dict[str, tuple[Kind, str]] = {
    "function_declaration": ("function", "name"),
    "generator_function_declaration": ("function", "name"),
    "class_declaration": ("class", "name"),
    "variable_declarator": ("function", "name"),
    "method_definition": ("function", "name"),
}
_JAVASCRIPT_WRAPPERS = frozenset({"export_statement", "lexical_declaration", "variable_declaration"})

_TYPESCRIPT_DEFINITIONS: dict[str, tuple[Kind, str]] = {
    **_JAVASCRIPT_DEFINITIONS,
    "abstract_class_declaration": ("class", "name"),
    "interface_declaration": ("type", "name"),
    "type_alias_declaration": ("type", "name"),
    "enum_declaration": ("type", "name"),
    "module": ("class", "name"),
    "internal_module": ("class", "name"),
    "function_signature": ("function", "name"),
    "method_signature": ("function", "name"),
    "abstract_method_signature": ("function", "name"),
}
_TYPESCRIPT_CONTAINERS = frozenset(
    {"class_declaration", "abstract_class_declaration", "module", "internal_module"}
)
# A bare `namespace Foo {}` parses as an expression statement holding the module.
_TYPESCRIPT_WRAPPERS = _JAVASCRIPT_WRAPPERS | {"ambient_declaration", "expression_statement"}


def _typescript(attribute: str) -> Grammar:
    return Grammar(
        module="tree_sitter_typescript",
        attribute=attribute,
        definitions=_TYPESCRIPT_DEFINITIONS,
        containers=_TYPESCRIPT_CONTAINERS,
        wrappers=_TYPESCRIPT_WRAPPERS,
        valued=frozenset({"variable_declarator"}),
    )


LANGUAGES: tuple[Language, ...] = (
    Language(name="Python", extensions=(".py",)),
    Language(
        name="JavaScript",
        extensions=(".js", ".mjs", ".cjs", ".jsx"),
        grammar=Grammar(
            module="tree_sitter_javascript",
            attribute="language",
            definitions=_JAVASCRIPT_DEFINITIONS,
            containers=frozenset({"class_declaration"}),
            wrappers=_JAVASCRIPT_WRAPPERS,
            valued=frozenset({"variable_declarator"}),
        ),
    ),
    Language(
        name="TypeScript",
        extensions=(".ts", ".mts", ".cts"),
        grammar=_typescript("language_typescript"),
    ),
    Language(name="TSX", extensions=(".tsx",), grammar=_typescript("language_tsx")),
    Language(
        name="Go",
        extensions=(".go",),
        grammar=Grammar(
            module="tree_sitter_go",
            attribute="language",
            definitions={
                "function_declaration": ("function", "name"),
                "method_declaration": ("method", "name"),
                "type_spec": ("type", "name"),
                "type_alias": ("type", "name"),
            },
            wrappers=frozenset({"type_declaration"}),
            receiver="receiver",
        ),
    ),
    Language(
        name="Rust",
        extensions=(".rs",),
        grammar=Grammar(
            module="tree_sitter_rust",
            attribute="language",
            definitions={
                "function_item": ("function", "name"),
                "function_signature_item": ("function", "name"),
                "struct_item": ("type", "name"),
                "enum_item": ("type", "name"),
                "union_item": ("type", "name"),
                "type_item": ("type", "name"),
                "trait_item": ("class", "name"),
                "impl_item": ("class", "type"),
                "mod_item": ("class", "name"),
                "macro_definition": ("function", "name"),
            },
            containers=frozenset({"trait_item", "impl_item", "mod_item"}),
        ),
    ),
    Language(
        name="Java",
        extensions=(".java",),
        grammar=Grammar(
            module="tree_sitter_java",
            attribute="language",
            definitions={
                "class_declaration": ("class", "name"),
                "interface_declaration": ("class", "name"),
                "enum_declaration": ("class", "name"),
                "record_declaration": ("class", "name"),
                "annotation_type_declaration": ("class", "name"),
                "method_declaration": ("function", "name"),
                "constructor_declaration": ("function", "name"),
            },
            containers=frozenset(
                {
                    "class_declaration",
                    "interface_declaration",
                    "enum_declaration",
                    "record_declaration",
                    "annotation_type_declaration",
                }
            ),
        ),
    ),
    Language(
        name="C#",
        extensions=(".cs",),
        grammar=Grammar(
            module="tree_sitter_c_sharp",
            attribute="language",
            definitions={
                "class_declaration": ("class", "name"),
                "interface_declaration": ("class", "name"),
                "struct_declaration": ("class", "name"),
                "enum_declaration": ("class", "name"),
                "record_declaration": ("class", "name"),
                "namespace_declaration": ("class", "name"),
                "delegate_declaration": ("type", "name"),
                "method_declaration": ("function", "name"),
                "constructor_declaration": ("function", "name"),
                "local_function_statement": ("function", "name"),
            },
            containers=frozenset(
                {
                    "class_declaration",
                    "interface_declaration",
                    "struct_declaration",
                    "enum_declaration",
                    "record_declaration",
                }
            ),
            # A top-level-statements `Program.cs` holds its functions in
            # global statements; a file-scoped `namespace App;` is a sibling
            # of the declarations and needs nothing.
            wrappers=frozenset({"global_statement"}),
            namespaces=frozenset({"namespace_declaration"}),
        ),
    ),
    Language(
        name="PHP",
        extensions=(".php",),
        grammar=Grammar(
            # `language_php` reads a file from its `<?php` tag; `language_php_only`
            # is for code already cut out of its HTML and is not used.
            module="tree_sitter_php",
            attribute="language_php",
            definitions={
                "function_definition": ("function", "name"),
                "class_declaration": ("class", "name"),
                "interface_declaration": ("class", "name"),
                "trait_declaration": ("class", "name"),
                "enum_declaration": ("class", "name"),
                "namespace_definition": ("class", "name"),
                "method_declaration": ("function", "name"),
            },
            containers=frozenset(
                {"class_declaration", "interface_declaration", "trait_declaration", "enum_declaration"}
            ),
            # The block form, `namespace App { ... }`; the common `namespace
            # App;` has no body and leaves the declarations at the top level.
            namespaces=frozenset({"namespace_definition"}),
        ),
    ),
    Language(
        name="Ruby",
        extensions=(".rb",),
        grammar=Grammar(
            module="tree_sitter_ruby",
            attribute="language",
            definitions={
                "class": ("class", "name"),
                "module": ("class", "name"),
                "method": ("function", "name"),
                "singleton_method": ("function", "name"),
            },
            containers=frozenset({"class"}),
            # `class << self` holds the class's own methods: its `def`s are
            # members of the enclosing class. Its statements sit in a
            # `body_statement`, which only a class, a module or a method has.
            wrappers=frozenset({"singleton_class", "body_statement"}),
            namespaces=frozenset({"module"}),
        ),
    ),
    Language(
        name="Kotlin",
        extensions=(".kt", ".kts"),
        grammar=Grammar(
            module="tree_sitter_kotlin",
            attribute="language",
            definitions={
                # One node for `class`, `data class`, `sealed class`, `enum
                # class`, `interface` and `abstract class`.
                "class_declaration": ("class", "name"),
                "object_declaration": ("class", "name"),
                "function_declaration": ("function", "name"),
                "type_alias": ("type", "type"),
            },
            containers=frozenset({"class_declaration", "object_declaration"}),
            bodies=frozenset({"class_body", "enum_class_body"}),
        ),
    ),
    Language(
        name="Swift",
        extensions=(".swift",),
        grammar=Grammar(
            module="tree_sitter_swift",
            attribute="language",
            definitions={
                # One node for `class`, `struct`, `enum`, `extension` and
                # `actor`; the name of an extension is the type it extends.
                "class_declaration": ("class", "name"),
                "protocol_declaration": ("class", "name"),
                "function_declaration": ("function", "name"),
                "protocol_function_declaration": ("function", "name"),
                # The name field is the literal `init`, so the head takes the
                # `(` suffix rule below, as a JavaScript `constructor(` does.
                "init_declaration": ("function", "name"),
                "typealias_declaration": ("type", "name"),
            },
            containers=frozenset({"class_declaration", "protocol_declaration"}),
        ),
    ),
)

_BY_EXTENSION = {
    extension: language for language in LANGUAGES for extension in language.extensions
}


def for_path(path: str) -> Language | None:
    """The language a file is outlined as, by extension, or None: not outlined."""
    name = path.rsplit("/", 1)[-1]
    if "." not in name:
        return None
    return _BY_EXTENSION.get("." + name.rsplit(".", 1)[-1].lower())


TEST_PREFIX_LANGUAGES = frozenset({".java", ".cs", ".php", ".kt", ".kts", ".swift"})
"""The extensions whose tests are named with a `test` prefix in either case
-- `testLogin` (JUnit, PHPUnit, XCTest, kotlin.test), `TestLogin` (xUnit,
NUnit), `test_login` -- so that prefix counts there. A test found by
annotation alone (`@Test void login()`, `[Fact]`) is not counted: the count
is a stamp for noticing change, not a verdict, and under-counting costs a
duller notice."""


def count_tests(path: str, symbols: Iterable[Symbol]) -> int:
    """Functions a test runner would collect by name: pytest's and unittest's
    `test_*`, Go's `Test*`, and `test*` in the languages of
    `TEST_PREFIX_LANGUAGES`. Other conventions (`it(...)`, `#[test]`) are calls
    or attributes, not declarations, and are not counted. One rule, stated in
    `samt sync`'s block and used again by `samt history`'s stamps, so the two
    numbers a reader may compare were counted the same way."""
    suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
    go = suffix == ".go"
    prefixed = suffix in TEST_PREFIX_LANGUAGES
    return sum(
        1
        for symbol in symbols
        if symbol.kind in ("function", "method")
        and (
            symbol.name.startswith("test_")
            or (go and symbol.name.startswith("Test"))
            or (prefixed and symbol.name[:4].lower() == "test")
        )
    )


PROBED: frozenset[str] = frozenset({"Python"})
"""The languages a load-bearing probe can neutralize a symbol in and `samt
seal` can write a sealed test for: `bearing.NEUTRALIZERS`'s keys, pinned
equal by a test, named here so that the doctor and the goal assistant can
ask without importing the module that works on a copy. A paired line
whose subject is in any other language reads `not probed`."""


def probeable(path: str) -> bool:
    """Whether a paired line naming `path` can be probed here: the file's
    language has a neutralizer."""
    language = for_path(path)
    return language is not None and language.name in PROBED


def unavailable(language: Language) -> str | None:
    """Why this language cannot be outlined in this process, or None if it can."""
    if language.grammar is None:
        return None
    loaded = _parser(language.grammar.module, language.grammar.attribute)
    return loaded if isinstance(loaded, str) else None


def outline(text: str, language: Language) -> tuple[list[Symbol], str | None]:
    """Every head in `text`, top level and one below, plus a note when the
    outline is known to be incomplete: the file did not parse cleanly, or a
    head could not be quoted verbatim (which the guard below refuses to show).

    Raises nothing. A Python file that is not Python yields no symbols and the
    note says so; a tree-sitter parse never fails outright, so a file with
    syntax errors yields what could be read and a note admitting the rest.
    """
    notes: list[str] = []
    if language.grammar is None:
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            return [], "not outlined: not valid Python"
        found = _python(tree)
    else:
        parser = _parser(language.grammar.module, language.grammar.attribute)
        if isinstance(parser, str):
            return [], f"not outlined: {language.name} parser unavailable"
        source = text.encode("utf-8")
        root = parser.parse(source).root_node
        found = _declared(root, language.grammar, source)
        if root.has_error:
            notes.append("outlined with syntax errors; symbols may be missing")

    symbols: list[Symbol] = []
    seen: set[tuple[str | None, str]] = set()
    dropped = 0
    for symbol in found:
        if symbol.text not in text:
            dropped += 1
            continue
        if (symbol.parent, symbol.text) in seen:
            continue
        seen.add((symbol.parent, symbol.text))
        symbols.append(symbol)
    if dropped:
        notes.append(f"{dropped} symbol(s) omitted: not quotable verbatim")
    return symbols, "; ".join(notes) or None


# --- Python: the standard library's own parser ---------------------------------


def _python(tree: ast.Module) -> list[Symbol]:
    """Module-level functions and classes, and the methods directly on those.

    `tree.body`, not `ast.walk`: walking would drag in every inner helper and
    comprehension scope, noise the model pays for by the token.

    An `async def` is recorded as a function with the head `def name`, which is
    still a literal substring of the source — evidence copied from the outline
    has to match.
    """
    symbols: list[Symbol] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(Symbol(kind="function", name=node.name, text=f"def {node.name}"))
        elif isinstance(node, ast.ClassDef):
            symbols.append(Symbol(kind="class", name=node.name, text=f"class {node.name}"))
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append(
                        Symbol(
                            kind="method",
                            name=child.name,
                            text=f"def {child.name}",
                            parent=node.name,
                        )
                    )
    return symbols


# --- everything else: tree-sitter ---------------------------------------------


@functools.cache
def _parser(module: str, attribute: str) -> Any:
    """A parser for the grammar, or a string saying why there is none.

    Cached per process: a grammar is loaded once and a failure is reported once.
    Every failure is caught — a missing wheel (`ImportError`), a grammar built
    for a different runtime (`ValueError` from the parser), a broken binary
    (`OSError`) — because the alternative is a snapshot that cannot be taken
    for want of one optional language.
    """
    try:
        from tree_sitter import Language as TSLanguage
        from tree_sitter import Parser

        grammar = importlib.import_module(module)
        return Parser(TSLanguage(getattr(grammar, attribute)()))
    except Exception as exc:  # noqa: BLE001 — any failure means "not available"
        return f"{type(exc).__name__}: {exc}"


def _declared(root: Any, grammar: Grammar, source: bytes) -> list[Symbol]:
    """The heads at the top level of `root`, and one level into containers."""
    symbols: list[Symbol] = []
    for node in root.named_children:
        _collect(node, grammar, source, node.start_byte, None, symbols)
    return symbols


def _collect(
    node: Any,
    grammar: Grammar,
    source: bytes,
    start: int,
    parent: str | None,
    symbols: list[Symbol],
) -> None:
    """Record `node` if it defines a name; look inside it if it wraps or holds
    definitions. `start` is where the head begins — the outermost wrapper, so
    an exported function's head keeps its `export`."""
    if node.type in grammar.wrappers:
        for child in node.named_children:
            _collect(child, grammar, source, start, parent, symbols)
        return
    if node.type not in grammar.definitions:
        return
    kind, name_field = grammar.definitions[node.type]
    name = node.child_by_field_name(name_field)
    if name is None or name.type in _NOT_A_NAME:
        return
    if node.type in grammar.valued:
        value = node.child_by_field_name("value")
        if value is None or value.type not in _FUNCTION_VALUES:
            return
    body = _body(node, grammar) if node.type in grammar.containers | grammar.namespaces else None
    if node.type in grammar.namespaces and body is None:
        return  # `namespace App;` names no scope the outline could show
    if node.type in grammar.containers and body is None:
        kind = "type"  # `mod tests;` — a name with nothing beneath it
    if parent is not None and kind == "function":
        kind = "method"
    owner = parent
    if kind == "method" and owner is None and grammar.receiver is not None:
        owner = _receiver_type(node.child_by_field_name(grammar.receiver), source)
    label = _text(source, name.start_byte, name.end_byte)
    head = _head(source, start, name.end_byte)
    if head == label and source[name.end_byte : name.end_byte + 1] == b"(":
        # A JavaScript method has no keyword: `constructor(` is the literal
        # form, and a bare `constructor` would match half the files on disk.
        # A Swift `init(` is the same case.
        head += "("
    symbols.append(Symbol(kind=kind, name=label, text=head, parent=owner))
    if body is None:
        return
    if node.type in grammar.namespaces:
        # A namespace is recorded and spends no level: what it holds is
        # collected as if it sat where the namespace sits, so `module App`,
        # `class Auth`, `def login` is still a class with its methods.
        for child in body.named_children:
            _collect(child, grammar, source, child.start_byte, parent, symbols)
    elif parent is None:
        for child in body.named_children:
            _collect(child, grammar, source, child.start_byte, label, symbols)


def _body(node: Any, grammar: Grammar) -> Any:
    """The node holding a container's members: its `body` field, or, where
    the grammar names none, its first child of a type in `bodies`."""
    body = node.child_by_field_name("body")
    if body is None and grammar.bodies:
        body = next((child for child in node.named_children if child.type in grammar.bodies), None)
    return body


def _head(source: bytes, start: int, end: int) -> str:
    """The source from `start` to `end`, or — when that spans lines (a decorator
    above a class, a grouped Go `type (`, generics broken across lines) — the
    name's own line up to the name. Either way a slice of the file."""
    head = _text(source, start, end)
    if "\n" in head:
        head = _text(source, source.rfind(b"\n", 0, end) + 1, end).lstrip()
    return head


def _receiver_type(receiver: Any, source: bytes) -> str | None:
    """The type a Go method is declared on: the first type identifier inside
    the receiver, under any pointer or generic wrapping."""
    if receiver is None:
        return None
    pending = list(receiver.named_children)
    while pending:
        node = pending.pop(0)
        if node.type == "type_identifier":
            return _text(source, node.start_byte, node.end_byte)
        pending.extend(node.named_children)
    return None


def _text(source: bytes, start: int, end: int) -> str:
    return source[start:end].decode("utf-8", errors="replace")
