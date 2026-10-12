"""The symbol outline beyond Python: TypeScript, TSX, JavaScript, Go, Rust,
and since 2026-10-12 Java, C#, PHP, Ruby, Kotlin and Swift.

One contract, whatever the language: every head the outline shows is a literal
substring of the file it came from, so the proposer can quote it as `contains`
evidence and the verifier's plain `in` will find it. These tests pin that for
each grammar, pin what each grammar lists (top level, members one level down,
no constants, no nested helpers), and pin the confessions — a grammar that is
missing, a file that does not parse, a bundle that is minified — as notes
rather than crashes. `test_snapshot.py` keeps owning the Python outline and
the caps; nothing here changes what those tests see.
"""

import sys
from pathlib import Path, PurePosixPath

import pytest

from samt import languages
from samt.models import Limits, definition_head, symbol_anchors
from samt.snapshot import render, symbols_by_path, take

JAVASCRIPT = '''\
import x from "y";

export default async function* gen() { yield 1; }
export function login(user) { return user; }
function helper() { const inner = () => 1; return inner; }
const useAuth = async () => { return 1; };
export const handler = function (e) {};
const API_URL = "https://example.test";
let a = 1, b = () => 2;
@injectable()
export class Foo extends Bar {
  static async load() {}
  constructor(x) { this.x = x; }
  get value() { return 1; }
  #secret() {}
  [Symbol.iterator]() {}
  field = () => 1;
}
export default function () {}
export { helper };
module.exports = { login };
'''

TYPESCRIPT = '''\
export abstract class Base<T> extends Foo {
  private override async run(): Promise<void> {}
  abstract build(): T;
  protected count = 0;
}
export interface Props { name: string; onClick(): void }
export type Id = string | number;
export const enum Color { Red, Green }
namespace Util {
  export function clamp(n: number) { return n; }
}
declare function greet(s: string): void;
export function over(a: string): string;
export function over(a: number): number;
export function over(a: any): any { return a; }
export = Util;
'''

TSX = '''\
import React from "react";
export default function App() { return <div>{1}</div>; }
export const Button = ({ label }: { label: string }) => <button>{label}</button>;
'''

GO = '''\
package main

import "fmt"

type Server struct{ port int }

type (
	A struct{}
	B int
)

type Handler interface{ Serve() }

func New(port int) *Server { return &Server{port} }

func (s *Server) Start() error { return nil }

func (b *Box[T]) Get() T { return b.v }

func (Server) Name() string { return "" }

var version = "1"
const debug = false
'''

RUST = '''\
use std::fmt;

#[derive(Debug)]
pub struct Point { x: i32 }

pub enum Shape { Circle, Square }

pub trait Area {
    fn area(&self) -> f64;
    fn describe(&self) -> String { String::new() }
}

impl Point {
    pub fn new(x: i32) -> Self { Point { x } }
    fn private(&self) {}
}

impl fmt::Display for Point {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result { Ok(()) }
}

unsafe impl<
    T: Send,
> Sync for Wrapper<T> {}

pub(crate) async fn run() {}
pub const unsafe extern "C" fn ffi() {}
const MAX: u32 = 1;
static mut COUNTER: u32 = 0;
type Alias = Vec<u8>;
mod tests {
    #[test]
    fn it_works() {}
}
mod other;
macro_rules! vec2 { () => {} }
'''

JAVA = '''\
package app;

import java.util.List;

@Service
public class Auth implements Gate {
    private final Store store;
    public Auth(Store s) { store = s; }
    public Session login(String u, String p) { return null; }
    @Override
    public boolean check() { return true; }
    static int count() { return 0; }
    void testLogin() {}
}

public interface Gate { boolean check(); }
public record Session(String id) {}
public enum Role { ADMIN, USER; void m() {} }
public @interface Ann { int v(); }
'''

CSHARP = '''\
using System;
namespace App.Auth;

public class Auth : IGate
{
    private readonly Store _store;
    public Auth(Store s) { _store = s; }
    public Session Login(string u, string p) => null;
    public bool Check() => true;
    public string Name { get; }
    public void TestLogin() {}
}
public interface IGate { bool Check(); }
public struct Point { public int X; public void Move() {} }
public record Session(string Id);
public enum Role { Admin, User }
public delegate void Handler(int x);
namespace Old { public class Legacy { void M() {} } }
'''

PHP = r'''<?php
namespace App\Auth;

final class Auth implements Gate
{
    public function __construct(private Store $store) {}
    public function login(string $u, string $p): ?Session { return null; }
    public static function check(): bool { return true; }
    public function testLogin(): void {}
}
interface Gate { public function check(): bool; }
trait Loggable { protected function log(string $m): void {} }
enum Role: string { case Admin = 'a'; public function label(): string { return ''; } }
#[Attribute]
final class Attr {}
function helper(): void {}
$f = function () {};
'''

RUBY = '''\
module App
  class Auth
    def initialize(store) = @store = store
    def login(u, p)
      nil
    end
    def self.check = true
    class << self
      def meta; end
    end
    def test_total; end
  end
  module Util
    def self.round(x) = x
  end
end

class Session < Base
  attr_reader :id
  def initialize(id) = @id = id
end

def helper; end
Alias = Shop::Cart
'''

KOTLIN = '''\
package app.auth

class Auth(private val store: Store) : Gate {
    fun login(u: String, p: String): Session? = null
    override fun check(): Boolean = true
    fun testLogin() {}
    companion object {
        fun make(): Auth = Auth(Store())
    }
}
interface Gate {
    fun check(): Boolean
}
data class Session(val id: String)
object Clock {
    fun now(): Long = 0
}
enum class Role { ADMIN, USER }
typealias Handler = (Int) -> Unit
fun Session.describe(): String = id
suspend fun fetch() {}
@Composable
fun Screen() {}
'''

SWIFT = '''\
import Foundation

final class Auth: Gate {
    private let store: Store
    init(store: Store) { self.store = store }
    func login(_ u: String, _ p: String) -> Session? { nil }
    static func check() -> Bool { true }
    func testLogin() {}
}
protocol Gate {
    func check() -> Bool
}
struct Session { let id: String; subscript(i: Int) -> Int { 0 } }
enum Role { case admin, user }
extension Session {
    func describe() -> String { id }
}
actor Counter { func inc() {} }
typealias Handler = (Int) -> Void
func helper() {}
'''

SOURCES = {
    "app.js": JAVASCRIPT,
    "app.ts": TYPESCRIPT,
    "App.tsx": TSX,
    "server.go": GO,
    "lib.rs": RUST,
    "Auth.java": JAVA,
    "Auth.cs": CSHARP,
    "auth.php": PHP,
    "auth.rb": RUBY,
    "Auth.kt": KOTLIN,
    "Auth.swift": SWIFT,
}

NEW = ("Auth.java", "Auth.cs", "auth.php", "auth.rb", "Auth.kt", "Auth.swift")
"""The six languages added on 2026-10-12 (the plan)."""

# (kind, parent, name, head) per file, in source order. The head column is the
# whole point: it is what the model sees and what the verifier looks for.
EXPECTED = {
    "app.js": [
        ("function", None, "gen", "export default async function* gen"),
        ("function", None, "login", "export function login"),
        ("function", None, "helper", "function helper"),
        ("function", None, "useAuth", "const useAuth"),
        ("function", None, "handler", "export const handler"),
        ("function", None, "b", "let a = 1, b"),
        ("class", None, "Foo", "export class Foo"),
        ("method", "Foo", "load", "static async load"),
        ("method", "Foo", "constructor", "constructor("),
        ("method", "Foo", "value", "get value"),
        ("method", "Foo", "#secret", "#secret("),
    ],
    "app.ts": [
        ("class", None, "Base", "export abstract class Base"),
        ("method", "Base", "run", "private override async run"),
        ("method", "Base", "build", "abstract build"),
        ("type", None, "Props", "export interface Props"),
        ("type", None, "Id", "export type Id"),
        ("type", None, "Color", "export const enum Color"),
        ("class", None, "Util", "namespace Util"),
        ("method", "Util", "clamp", "export function clamp"),
        ("function", None, "greet", "declare function greet"),
        ("function", None, "over", "export function over"),
    ],
    "App.tsx": [
        ("function", None, "App", "export default function App"),
        ("function", None, "Button", "export const Button"),
    ],
    "server.go": [
        ("type", None, "Server", "type Server"),
        ("type", None, "A", "A"),
        ("type", None, "B", "B"),
        ("type", None, "Handler", "type Handler"),
        ("function", None, "New", "func New"),
        ("method", "Server", "Start", "func (s *Server) Start"),
        ("method", "Box", "Get", "func (b *Box[T]) Get"),
        ("method", "Server", "Name", "func (Server) Name"),
    ],
    "lib.rs": [
        ("type", None, "Point", "pub struct Point"),
        ("type", None, "Shape", "pub enum Shape"),
        ("class", None, "Area", "pub trait Area"),
        ("method", "Area", "area", "fn area"),
        ("method", "Area", "describe", "fn describe"),
        ("class", None, "Point", "impl Point"),
        ("method", "Point", "new", "pub fn new"),
        ("method", "Point", "private", "fn private"),
        ("class", None, "Point", "impl fmt::Display for Point"),
        ("method", "Point", "fmt", "fn fmt"),
        ("class", None, "Wrapper<T>", "> Sync for Wrapper<T>"),
        ("function", None, "run", "pub(crate) async fn run"),
        ("function", None, "ffi", 'pub const unsafe extern "C" fn ffi'),
        ("type", None, "Alias", "type Alias"),
        ("class", None, "tests", "mod tests"),
        ("method", "tests", "it_works", "fn it_works"),
        ("type", None, "other", "mod other"),
        ("function", None, "vec2", "macro_rules! vec2"),
    ],
    "Auth.java": [
        ("class", None, "Auth", "public class Auth"),
        ("method", "Auth", "Auth", "public Auth"),
        ("method", "Auth", "login", "public Session login"),
        ("method", "Auth", "check", "public boolean check"),
        ("method", "Auth", "count", "static int count"),
        ("method", "Auth", "testLogin", "void testLogin"),
        ("class", None, "Gate", "public interface Gate"),
        ("method", "Gate", "check", "boolean check"),
        ("class", None, "Session", "public record Session"),
        ("class", None, "Role", "public enum Role"),
        ("class", None, "Ann", "public @interface Ann"),
    ],
    "Auth.cs": [
        ("class", None, "Auth", "public class Auth"),
        ("method", "Auth", "Auth", "public Auth"),
        ("method", "Auth", "Login", "public Session Login"),
        ("method", "Auth", "Check", "public bool Check"),
        ("method", "Auth", "TestLogin", "public void TestLogin"),
        ("class", None, "IGate", "public interface IGate"),
        ("method", "IGate", "Check", "bool Check"),
        ("class", None, "Point", "public struct Point"),
        ("method", "Point", "Move", "public void Move"),
        ("type", None, "Session", "public record Session"),
        ("class", None, "Role", "public enum Role"),
        ("type", None, "Handler", "public delegate void Handler"),
        ("class", None, "Old", "namespace Old"),
        ("class", None, "Legacy", "public class Legacy"),
        ("method", "Legacy", "M", "void M"),
    ],
    "auth.php": [
        ("class", None, "Auth", "final class Auth"),
        ("method", "Auth", "__construct", "public function __construct"),
        ("method", "Auth", "login", "public function login"),
        ("method", "Auth", "check", "public static function check"),
        ("method", "Auth", "testLogin", "public function testLogin"),
        ("class", None, "Gate", "interface Gate"),
        ("method", "Gate", "check", "public function check"),
        ("class", None, "Loggable", "trait Loggable"),
        ("method", "Loggable", "log", "protected function log"),
        ("class", None, "Role", "enum Role"),
        ("method", "Role", "label", "public function label"),
        ("class", None, "Attr", "final class Attr"),
        ("function", None, "helper", "function helper"),
    ],
    "auth.rb": [
        ("class", None, "App", "module App"),
        ("class", None, "Auth", "class Auth"),
        ("method", "Auth", "initialize", "def initialize"),
        ("method", "Auth", "login", "def login"),
        ("method", "Auth", "check", "def self.check"),
        ("method", "Auth", "meta", "def meta"),
        ("method", "Auth", "test_total", "def test_total"),
        ("class", None, "Util", "module Util"),
        ("function", None, "round", "def self.round"),
        ("class", None, "Session", "class Session"),
        ("method", "Session", "initialize", "def initialize"),
        ("function", None, "helper", "def helper"),
    ],
    "Auth.kt": [
        ("class", None, "Auth", "class Auth"),
        ("method", "Auth", "login", "fun login"),
        ("method", "Auth", "check", "override fun check"),
        ("method", "Auth", "testLogin", "fun testLogin"),
        ("class", None, "Gate", "interface Gate"),
        ("method", "Gate", "check", "fun check"),
        ("type", None, "Session", "data class Session"),
        ("class", None, "Clock", "object Clock"),
        ("method", "Clock", "now", "fun now"),
        ("class", None, "Role", "enum class Role"),
        ("type", None, "Handler", "typealias Handler"),
        ("function", None, "describe", "fun Session.describe"),
        ("function", None, "fetch", "suspend fun fetch"),
        ("function", None, "Screen", "fun Screen"),
    ],
    "Auth.swift": [
        ("class", None, "Auth", "final class Auth"),
        ("method", "Auth", "init", "init("),
        ("method", "Auth", "login", "func login"),
        ("method", "Auth", "check", "static func check"),
        ("method", "Auth", "testLogin", "func testLogin"),
        ("class", None, "Gate", "protocol Gate"),
        ("method", "Gate", "check", "func check"),
        ("class", None, "Session", "struct Session"),
        ("class", None, "Role", "enum Role"),
        ("class", None, "Session", "extension Session"),
        ("method", "Session", "describe", "func describe"),
        ("class", None, "Counter", "actor Counter"),
        ("method", "Counter", "inc", "func inc"),
        ("type", None, "Handler", "typealias Handler"),
        ("function", None, "helper", "func helper"),
    ],
}


def write(root: Path, path: str, text: str = "") -> Path:
    location = root / path
    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_text(text, encoding="utf-8")
    return location


def entry(snapshot, path: str):
    return next(entry for entry in snapshot.files if entry.path == path)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Every sample file, plus a Python one, in one project."""
    for path, text in SOURCES.items():
        write(tmp_path, path, text)
    write(tmp_path, "tool.py", "def main():\n    pass\n")
    return tmp_path


@pytest.fixture
def grammars_reloaded():
    """Forget any cached parser so a test can stand in for a missing grammar,
    and forget the stand-in afterwards so the next test gets the real one."""
    languages._parser.cache_clear()
    yield
    languages._parser.cache_clear()


# --- what each language lists ---------------------------------------------------


@pytest.mark.parametrize("path", sorted(SOURCES))
def test_the_outline_lists_top_level_declarations_and_their_members(project: Path, path: str):
    symbols = entry(take(project), path).symbols
    assert [(s.kind, s.parent, s.name, s.text) for s in symbols] == EXPECTED[path]


@pytest.mark.parametrize("path", sorted(SOURCES))
def test_every_head_is_a_literal_substring_of_its_file(project: Path, path: str):
    # The round-trip guarantee, in every language: the proposer copies a head
    # into `contains` evidence and the verifier re-reads the file with `in`.
    heads = symbols_by_path(render(take(project)))[path]
    assert heads
    for head in heads:
        assert head in SOURCES[path]


NO_KEYWORD = {
    # A JavaScript or TypeScript method declares its name with no keyword.
    "static async load",
    "constructor(",
    "get value",
    "#secret(",
    "private override async run",
    "abstract build",
    # A Go type inside a `type (...)` group: the keyword is on the group's line.
    "A",
    "B",
    # A head that spans lines falls back to the name's own line.
    "> Sync for Wrapper<T>",
    # A Java or C# constructor, and a method whose return type is not `void`:
    # the head is the file's words and carries no declaring keyword.
    "public Auth",
    "public Session login",
    "public boolean check",
    "static int count",
    "boolean check",
    "public Session Login",
    "public bool Check",
    "bool Check",
    # A Swift `init(` has no keyword, as a JavaScript `constructor(` has none.
    "init(",
}
"""The heads the outline produces that `models.definition_head` does not take
for one. A criterion cannot anchor these by quoting them -- a claim can still
ground on them from the outline -- and the list is closed: a new shape here is
a decision, not a drift."""


@pytest.mark.parametrize("path", [*sorted(SOURCES), "tool.py"])
def test_a_quoted_head_is_an_anchor_in_every_language_the_outline_reads(project: Path, path: str):
    # `definition_head` is what lets a goal quote a symbol; this pins it to
    # the shapes the outline itself writes, so the two cannot drift apart.
    heads = symbols_by_path(render(take(project)))[path]
    assert heads
    refused = {head for head in heads if not definition_head(head, PurePosixPath(path))}
    assert refused == NO_KEYWORD & set(heads)
    for head in set(heads) - NO_KEYWORD:
        assert symbol_anchors(f"`{path}` defines `{head}`") == [(PurePosixPath(path), head)]


def test_the_keyword_table_covers_exactly_the_extensions_samt_outlines():
    # A keyword is scoped by the file's language; a language that enters the
    # outline without entering this table would have no quotable head at all.
    from samt.models import HEAD_KEYWORDS

    outlined = {extension for language in languages.LANGUAGES for extension in language.extensions}
    assert set(HEAD_KEYWORDS) == outlined


@pytest.mark.parametrize("path", sorted(SOURCES))
def test_a_head_is_one_line_and_never_looks_like_a_note(project: Path, path: str):
    # `symbols_by_path` tells a note from a head by the leading parenthesis,
    # and a head with a newline could not be rendered as one line at all.
    for symbol in entry(take(project), path).symbols:
        assert "\n" not in symbol.text
        assert not symbol.text.startswith("(")


def test_a_file_never_reaches_the_render(project: Path):
    text = render(take(project))
    for marker in ("https://example.test", "return user", "String::new()", "&Server{port}"):
        assert marker not in text


def test_a_nested_function_is_not_outlined(project: Path):
    names = [s.name for s in entry(take(project), "app.js").symbols]
    assert "inner" not in names


def test_a_constant_is_not_outlined_in_any_language(project: Path):
    snapshot = take(project)
    assert "API_URL" not in [s.name for s in entry(snapshot, "app.js").symbols]
    assert "version" not in [s.name for s in entry(snapshot, "server.go").symbols]
    assert "MAX" not in [s.name for s in entry(snapshot, "lib.rs").symbols]


def test_a_class_field_holding_an_arrow_function_is_not_a_member(project: Path):
    snapshot = take(project)
    assert "field" not in [s.name for s in entry(snapshot, "app.js").symbols]
    assert "count" not in [s.name for s in entry(snapshot, "app.ts").symbols]


def test_a_member_records_its_container(project: Path):
    snapshot = take(project)
    by_name = {(s.parent, s.name): s for s in entry(snapshot, "lib.rs").symbols}
    assert by_name[("Point", "new")].kind == "method"
    assert by_name[("Area", "area")].kind == "method"


def test_members_render_indented_under_their_container(project: Path):
    text = render(take(project))
    assert "  export class Foo\n    static async load\n    constructor(\n" in text
    assert "  impl Point\n    pub fn new\n" in text


def test_a_go_method_names_its_receiver_type_under_pointer_and_generic(project: Path):
    by_name = {s.name: s for s in entry(take(project), "server.go").symbols}
    assert by_name["Start"].parent == "Server"
    assert by_name["Get"].parent == "Box"
    assert by_name["Name"].parent == "Server"


def test_a_javascript_method_keeps_its_parenthesis(project: Path):
    # `constructor(` is the literal form; a bare `constructor` would be found in
    # half the files on disk.
    by_name = {s.name: s for s in entry(take(project), "app.js").symbols}
    assert by_name["constructor"].text == "constructor("


def test_an_overloaded_function_is_listed_once(project: Path):
    heads = [s.text for s in entry(take(project), "app.ts").symbols]
    assert heads.count("export function over") == 1


def test_a_head_spanning_lines_falls_back_to_the_names_own_line(project: Path):
    # A decorator above the class, and generics broken across lines: the head
    # is still a slice of the file, just a shorter one.
    snapshot = take(project)
    assert "export class Foo" in [s.text for s in entry(snapshot, "app.js").symbols]
    assert "> Sync for Wrapper<T>" in [s.text for s in entry(snapshot, "lib.rs").symbols]


def test_anonymous_exports_and_re_exports_are_skipped(project: Path):
    heads = [s.text for s in entry(take(project), "app.js").symbols]
    assert not any("export default function" == head for head in heads)
    assert not any("helper" == head for head in heads)


# --- which files are outlined ----------------------------------------------------


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("a.js", "JavaScript"),
        ("a.mjs", "JavaScript"),
        ("a.cjs", "JavaScript"),
        ("a.jsx", "JavaScript"),
        ("a.ts", "TypeScript"),
        ("a.mts", "TypeScript"),
        ("a.cts", "TypeScript"),
        ("a.d.ts", "TypeScript"),
        ("a.tsx", "TSX"),
        ("a.go", "Go"),
        ("a.rs", "Rust"),
        ("a.py", "Python"),
        ("src/deep/A.GO", "Go"),
        ("Auth.java", "Java"),
        ("Auth.cs", "C#"),
        ("auth.php", "PHP"),
        ("auth.rb", "Ruby"),
        ("Auth.kt", "Kotlin"),
        ("build.gradle.kts", "Kotlin"),
        ("Auth.swift", "Swift"),
    ],
)
def test_an_extension_maps_to_its_language(path: str, name: str):
    assert languages.for_path(path).name == name


@pytest.mark.parametrize("path", ["README.md", "Makefile", ".gitignore", "a.tar.gz", "a.json", "a.scala", "a.c"])
def test_other_files_are_not_outlined(path: str):
    assert languages.for_path(path) is None


def test_a_minified_bundle_is_listed_but_not_outlined(tmp_path: Path):
    write(tmp_path, "static/app.min.js", "function a(){}function b(){}")
    write(tmp_path, "static/app.js", "function a(){}")
    snapshot = take(tmp_path)
    assert entry(snapshot, "static/app.min.js").symbols == []
    assert entry(snapshot, "static/app.min.js").note == "not outlined: minified"
    assert [s.text for s in entry(snapshot, "static/app.js").symbols] == ["function a"]
    assert snapshot.truncated is True


# --- confessions ---------------------------------------------------------------


def test_a_file_with_syntax_errors_is_outlined_as_far_as_it_goes_and_says_so(tmp_path: Path):
    write(tmp_path, "app.ts", "export function ok() {}\nexport function also() {}\n}}}\n")
    snapshot = take(tmp_path)
    assert [s.text for s in entry(snapshot, "app.ts").symbols] == [
        "export function ok",
        "export function also",
    ]
    assert entry(snapshot, "app.ts").note == "outlined with syntax errors; symbols may be missing"
    assert snapshot.truncated is True


def test_a_missing_grammar_is_a_note_in_two_places_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, grammars_reloaded
):
    real = languages.importlib.import_module

    def import_module(name: str):
        if name == "tree_sitter_go":
            raise ImportError("No module named 'tree_sitter_go'")
        return real(name)

    monkeypatch.setattr(languages.importlib, "import_module", import_module)
    write(tmp_path, "a.go", GO)
    write(tmp_path, "b.go", GO)
    write(tmp_path, "lib.rs", RUST)
    snapshot = take(tmp_path)
    # Under each file, for the model reading the listing...
    for path in ("a.go", "b.go"):
        assert entry(snapshot, path).symbols == []
        assert entry(snapshot, path).note == "not outlined: Go parser unavailable"
    # ...and once in the notes, with the reason, for whoever asks why.
    assert snapshot.notes == ["Go files not outlined: ImportError: No module named 'tree_sitter_go'"]
    assert snapshot.truncated is True
    # The other languages are untouched.
    assert entry(snapshot, "lib.rs").symbols


def test_a_grammar_that_fails_to_load_is_a_note_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, grammars_reloaded
):
    # An ABI mismatch or a broken binary raises from inside tree-sitter; any
    # failure at all means "not available", never a crash.
    class Broken:
        @staticmethod
        def language():
            raise RuntimeError("Incompatible Language version 99")

    monkeypatch.setattr(languages.importlib, "import_module", lambda name: Broken())
    write(tmp_path, "lib.rs", RUST)
    snapshot = take(tmp_path)
    assert entry(snapshot, "lib.rs").note == "not outlined: Rust parser unavailable"
    assert snapshot.notes == ["Rust files not outlined: RuntimeError: Incompatible Language version 99"]


def test_the_symbol_cap_applies_in_every_language(tmp_path: Path):
    write(tmp_path, "app.ts", "".join(f"export function f{i}() {{}}\n" for i in range(5)))
    snapshot = take(tmp_path, Limits(max_symbols_per_file=2))
    assert [s.name for s in entry(snapshot, "app.ts").symbols] == ["f0", "f1"]
    assert entry(snapshot, "app.ts").note == "outline truncated: 2 of 5 symbols shown"


def test_the_outline_budget_is_shared_across_languages(tmp_path: Path):
    write(tmp_path, "a.go", GO)
    write(tmp_path, "b.py", "def x():\n    pass\n")
    write(tmp_path, "c.rs", RUST)
    snapshot = take(tmp_path, Limits(max_outlined_files=1))
    assert entry(snapshot, "a.go").symbols
    assert entry(snapshot, "b.py").note == "not outlined: budget spent"
    assert entry(snapshot, "c.rs").note == "not outlined: budget spent"


def test_a_wide_typescript_project_renders_a_fraction_of_its_own_size(tmp_path: Path):
    body = "".join(
        f"export function f{i}() {{\n" + "  const value = 'x'.repeat(80);\n" * 20 + "  return value;\n}\n\n"
        for i in range(5)
    )
    for index in range(300):
        write(tmp_path, f"src/mod{index}.ts", body)
    text = render(take(tmp_path))
    assert len(text) * 20 < len(body) * 300
    assert "const value" not in text


# --- the six languages of 2026-10-12 --------------------------------------------


def test_the_six_new_fixtures_parse_cleanly(project: Path):
    snapshot = take(project)
    for path in NEW:
        assert entry(snapshot, path).note is None, path


def test_a_namespace_is_recorded_and_spends_no_level(tmp_path: Path):
    # Ruby's convention is `module` -> `class` -> `def`, three deep; a C# or
    # PHP block `namespace` the same. Under the two-level rule alone not one
    # method would be outlined, so a namespace is recorded and what it holds
    # is collected at the level the namespace sits on -- nested modules too.
    write(tmp_path, "nested.rb", "module A\n  module B\n    class C\n      def m; end\n    end\n  end\nend\n")
    write(tmp_path, "Old.cs", "namespace Old {\n    public class Legacy {\n        void M() {}\n    }\n}\n")
    write(tmp_path, "block.php", "<?php\nnamespace App {\n    class Inside { public function m() {} }\n    function f() {}\n}\n")
    snapshot = take(tmp_path)
    assert [(s.kind, s.parent, s.text) for s in entry(snapshot, "nested.rb").symbols] == [
        ("class", None, "module A"),
        ("class", None, "module B"),
        ("class", None, "class C"),
        ("method", "C", "def m"),
    ]
    assert [(s.kind, s.parent, s.text) for s in entry(snapshot, "Old.cs").symbols] == [
        ("class", None, "namespace Old"),
        ("class", None, "public class Legacy"),
        ("method", "Legacy", "void M"),
    ]
    assert [(s.kind, s.parent, s.text) for s in entry(snapshot, "block.php").symbols] == [
        ("class", None, "namespace App"),
        ("class", None, "class Inside"),
        ("method", "Inside", "public function m"),
        ("function", None, "function f"),
    ]


def test_a_namespace_without_a_body_is_not_recorded(tmp_path: Path):
    # `namespace App;` and C#'s file-scoped form name no scope the outline
    # could show; the declarations beside them are at the top level already.
    write(tmp_path, "plain.php", "<?php\nnamespace App;\nclass Inside {}\n")
    write(tmp_path, "Scoped.cs", "namespace App.Auth;\npublic class Auth {}\n")
    snapshot = take(tmp_path)
    assert [s.text for s in entry(snapshot, "plain.php").symbols] == ["class Inside"]
    assert [s.text for s in entry(snapshot, "Scoped.cs").symbols] == ["public class Auth"]


def test_a_rust_mod_still_spends_a_level(tmp_path: Path):
    # Unchanged on purpose: making `mod` a namespace would change every Rust
    # outline, the recordings and the measured transcripts for no reported
    # problem (the plan).
    write(tmp_path, "lib.rs", "mod a {\n    mod b {\n        fn f() {}\n    }\n}\n")
    assert [(s.parent, s.text) for s in entry(take(tmp_path), "lib.rs").symbols] == [(None, "mod a"), ("a", "mod b")]


def test_a_class_method_under_class_shift_self_is_a_member_of_the_class(project: Path):
    by_name = {(s.parent, s.name): s for s in entry(take(project), "auth.rb").symbols}
    assert by_name[("Auth", "meta")].text == "def meta"
    assert by_name[("Auth", "check")].text == "def self.check"


def test_a_dotted_last_word_binds_to_the_file_on_the_line():
    # `fun Session.describe` and `def self.check` end in a dotted word that
    # `file_shaped` would read as a file if it ever reached the path regex;
    # the span is consumed first, and the anchor is on the file named.
    assert symbol_anchors("`Auth.kt` defines `fun Session.describe`") == [(PurePosixPath("Auth.kt"), "fun Session.describe")]
    assert symbol_anchors("`auth.rb` defines `def self.check`") == [(PurePosixPath("auth.rb"), "def self.check")]


def test_a_kotlin_one_line_body_is_noted_and_loses_nothing_at_the_top_level(tmp_path: Path):
    # The grammar sets has_error on a class body written on one line and not
    # on the same code across lines; the outline records what it read and
    # says so, as it does for any file with syntax errors (the ideas list).
    write(tmp_path, "oneline.kt", "object Singleton { fun f() {} }\n")
    write(tmp_path, "lines.kt", "object Singleton {\n    fun f() {}\n}\n")
    snapshot = take(tmp_path)
    assert [s.text for s in entry(snapshot, "oneline.kt").symbols] == ["object Singleton"]
    assert entry(snapshot, "oneline.kt").note == "outlined with syntax errors; symbols may be missing"
    assert [s.text for s in entry(snapshot, "lines.kt").symbols] == ["object Singleton", "fun f"]
    assert entry(snapshot, "lines.kt").note is None


def test_a_kotlin_companion_member_is_not_outlined(project: Path):
    # Three levels down (class -> companion object -> fun): not reached.
    assert "make" not in [s.name for s in entry(take(project), "Auth.kt").symbols]


def test_a_swift_function_declares_two_name_fields_and_the_first_is_its_name(project: Path):
    # The grammar gives a function's identifier and its return type the same
    # field name; `child_by_field_name` returns the first. Pinned against the
    # grammar itself so a release that reorders them is caught here.
    import importlib

    from tree_sitter import Language as TSLanguage
    from tree_sitter import Parser

    source = b"func login() -> Session { Session() }\n"
    root = Parser(TSLanguage(importlib.import_module("tree_sitter_swift").language())).parse(source).root_node
    function = next(node for node in root.named_children if node.type == "function_declaration")
    named = [function.children[i].type for i in range(function.child_count) if function.field_name_for_child(i) == "name"]
    assert named == ["simple_identifier", "user_type"]
    by_name = {s.name: s for s in entry(take(project), "Auth.swift").symbols}
    assert by_name["login"].text == "func login"


def test_a_swift_init_keeps_its_parenthesis(project: Path):
    by_name = {(s.parent, s.name): s for s in entry(take(project), "Auth.swift").symbols}
    assert by_name[("Auth", "init")].text == "init("


def test_a_source_language_without_an_outline_is_said_under_the_file_and_once_per_kind(tmp_path: Path):
    # The difference finding 4 of the audit found missing: "declares nothing"
    # and "could not be read" looked the same to the model. A source kind
    # outside the table is said; a markdown or JSON file keeps its bare line.
    write(tmp_path, "a.scala", "object A\n")
    write(tmp_path, "b.scala", "object B\n")
    write(tmp_path, "c.dart", "class C {}\n")
    write(tmp_path, "README.md", "# A\n")
    write(tmp_path, "x.json", "{}\n")
    snapshot = take(tmp_path)
    assert entry(snapshot, "a.scala").note == "not outlined: no outline for .scala"
    assert entry(snapshot, "c.dart").note == "not outlined: no outline for .dart"
    assert entry(snapshot, "README.md").note is None
    assert entry(snapshot, "x.json").note is None
    assert snapshot.notes == [
        "2 .scala files not outlined: no outline for that language",
        "1 .dart file not outlined: no outline for that language",
    ]
    # The table, not this walk cut short: a path the walk did not list is
    # still new, and a quoted path is still bound by the listing.
    assert snapshot.truncated is False
    assert "  (not outlined: no outline for .scala)" in render(snapshot)


@pytest.mark.parametrize(
    ("path", "source", "expected"),
    [
        ("Auth.java", JAVA, 1),
        ("Auth.cs", CSHARP, 1),
        ("auth.php", PHP, 1),
        ("auth.rb", RUBY, 1),
        ("Auth.kt", KOTLIN, 1),
        ("Auth.swift", SWIFT, 1),
        ("tests/AuthTest.java", "public class AuthTest {\n    void testLogin() {}\n    void TestOther() {}\n    void login() {}\n}\n", 2),
        ("a.py", "def testLogin():\n    pass\n", 0),
        ("a.go", "package a\n\nfunc testLogin() {}\n", 0),
    ],
)
def test_a_test_prefix_counts_in_the_languages_that_name_tests_that_way(tmp_path: Path, path: str, source: str, expected: int):
    # `testLogin`, `TestLogin` and `test_login` are what JUnit, xUnit,
    # PHPUnit, kotlin.test and XCTest collect; Python keeps `test_` and Go
    # keeps `Test`. A test found by annotation alone is not counted.
    write(tmp_path, path, source)
    assert languages.count_tests(path, entry(take(tmp_path), path).symbols) == expected


# --- reading the render back ---------------------------------------------------


def test_symbols_by_path_round_trips_a_mixed_project(project: Path):
    snapshot = take(project)
    outline = symbols_by_path(render(snapshot))
    assert set(outline) == {entry.path for entry in snapshot.files}
    for entry_ in snapshot.files:
        assert outline[entry_.path] == {s.text for s in entry_.symbols}
    assert "def main" in outline["tool.py"]
    assert "func (s *Server) Start" in outline["server.go"]


def test_two_runs_render_the_same_bytes(project: Path):
    assert render(take(project)) == render(take(project))


# --- the boundary ---------------------------------------------------------------


def test_importing_languages_pulls_in_no_llm_sdk():
    for module in list(sys.modules):
        if module in ("openai", "samt.proposer") or module.startswith("openai."):
            del sys.modules[module]
    import samt.languages  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules


def test_the_verifier_does_not_read_the_outline():
    # The verifier checks evidence against the file, never against what the
    # model was shown: a wrong head has to fail on disk, not in a lookup.
    import samt.verifier

    source = Path(samt.verifier.__file__).read_text(encoding="utf-8")
    assert "languages" not in source
    assert "tree_sitter" not in source
