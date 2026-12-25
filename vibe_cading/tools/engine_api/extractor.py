# SPDX-License-Identifier: Apache-2.0

"""AST walker that extracts engine API records from ``vibe_cading/**`` and ``parts/**``.

Pure stdlib: imports nothing from CadQuery or the model packages themselves
so it runs deterministically in CI without needing the geometry stack.

Public surface
--------------
- ``extract_classes(roots)`` — discover and extract class records under the
  supplied directory roots.
- ``Param``, ``Constructor``, ``ClassRecord`` dataclasses mirroring the JSON
  schema produced by ``tools/gen_engine_api.py``.
- ``SCHEMA_VERSION`` — pinned schema version string. Bumped in lockstep
  with the validator (see ``.agents/plans/engine-api-json.md`` §8).

Discovery rule (brief §3)
-------------------------
Include any top-level ``ast.ClassDef`` whose name does not start with ``_``
and which is not abstract. A class is considered abstract if any of its
bases reads as ``ABC`` / ``abc.ABC`` *or* it has at least one method
decorated with ``@abstractmethod``.

Field derivation rules (brief §2)
---------------------------------
- ``module``: posix path of the file relative to the repo root, dotted,
  minus ``.py``.
- ``constructors[]``: ``__init__`` (kind="init") plus every
  ``@classmethod`` whose name does not start with ``_`` (kind="classmethod").
- ``params[]``: iterate ``func.args.args`` skipping the leading ``self`` /
  ``cls``. Annotations are emitted verbatim via ``ast.unparse``;
  ``"Any"`` is used when no annotation is present. ``default`` is the
  ``ast.unparse`` of the default expression (so it round-trips as a
  source-equivalent string), present iff the parameter has a default.
- ``units``: suffix-inferred (see ``_units_for_param``); ``deg`` for
  ``*_angle``, ``mm`` for the standard length-like suffixes, otherwise
  ``null``.
- ``capabilities``: ordered subset of ``["solid", "cutter", "male",
  "assembly"]`` computed across the class and resolved intra-repo AST
  ancestors.
- ``result_accessor``: derived strictly from ``capabilities`` via
  ``_result_accessor_for_capabilities`` (``".solid"`` / ``".to_cutter()"`` /
  ``".male()"`` / ``".assembly_pieces()"`` / ``null``).
- ``assembly_members``: ordered, deduplicated canonical FQNs of catalog
  classes composed by an assembly (empty list for non-assemblies).
- ``related_classes``: sorted, deduplicated canonical FQNs of related
  companion/sibling/parent classes (auto-inverted from ``assembly_members``
  and symmetrized from module-level ``_API_RELATIONS``).
- ``mating_plane``: concise mating-plane / assembly-datum hint declared via
  module-level ``_API_RELATIONS`` (``null`` when unspecified).
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

# Pinned schema version. Bumped in lockstep with the validator (which
# imports this constant) per design brief §8.
SCHEMA_VERSION = "1.4"

# Canonical closed capability taxonomy and emission order (schema 1.4).
_CAPABILITY_ORDER: tuple[str, ...] = ("solid", "cutter", "male", "assembly")

# Allowed per-class keys inside module-level ``_API_RELATIONS`` dicts (schema 1.4).
_API_RELATIONS_KEYS: frozenset[str] = frozenset({
    "assembly_members",
    "related_classes",
    "mating_plane",
})


# Parameter-name suffixes that imply mm. Ordered alphabetically for
# readability; lookup is by membership so order does not matter.
_MM_SUFFIXES: tuple[str, ...] = (
    "_clearance",
    "_depth",
    "_diameter",
    "_height",
    "_length",
    "_lift",
    "_offset",
    "_overlap",
    "_pitch",
    "_radius",
    "_thickness",
    "_tolerance",
    "_width",
)


# Bare parameter names that imply mm. The suffix matcher below only fires
# on ``_<suffix>`` forms (e.g. ``flange_thickness``); bare names like
# ``thickness`` need an exact-match table to avoid emitting ``units: null``
# for genuinely length-like params. ``module`` (gear-module ratio) and
# ``teeth`` (count) are deliberately excluded.
_MM_BARE_NAMES: frozenset[str] = frozenset({
    "bore",
    "depth",
    "diameter",
    "height",
    "length",
    "pitch",
    "radius",
    "size",
    "thickness",
    "tolerance",
    "width",
})


@dataclass
class Param:
    """A constructor / classmethod parameter record."""

    name: str
    type: str
    required: bool
    default: str | None = None  # ast.unparse of default expr; None if required.
    units: str | None = None  # "mm" / "deg" / None.
    # Schema 1.1 additive fields (design §D1/§D4). Both are always-present
    # keys in the wire output (``null`` when absent), matching the existing
    # ``units`` always-present convention.
    allowed_values: list | None = None  # closed enum set | None (free-form).
    value_doc: dict | None = None  # {value: gloss} | None (render-only hint).

    def to_dict(self) -> dict:
        out: dict = {
            "name": self.name,
            "type": self.type,
            "required": self.required,
        }
        if not self.required:
            # Schema requires `default` present iff `required is false`. We
            # carry None through verbatim (e.g. ``flange_diameter: float | None
            # = None`` -> default="None").
            out["default"] = self.default
        out["units"] = self.units
        # Always-present 1.1 keys, immediately after ``units`` (design §D4).
        # ``null`` when the param is free-form / has no gloss.
        out["allowed_values"] = self.allowed_values
        out["value_doc"] = self.value_doc
        return out


@dataclass
class Constructor:
    """A constructor entry: ``__init__`` or a public classmethod."""

    kind: str  # "init" | "classmethod" | "factory" (factory reserved).
    name: str
    doc: str | None
    params: list[Param] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "name": self.name,
            "doc": self.doc,
            "params": [p.to_dict() for p in self.params],
        }


@dataclass
class ClassRecord:
    """A discovered class record."""

    module: str
    name: str
    fqn: str
    doc: str | None
    constructors: list[Constructor]
    result_accessor: str | None  # ".solid" / ".to_cutter()" / ".male()" / ".assembly_pieces()" / null.
    capabilities: list[str] = field(default_factory=list)
    design: dict | None = None  # Schema 1.3 always-present additive DesignSpec dict.
    # Schema 1.4 always-present additive assembly/relationship fields.
    assembly_members: list[str] = field(default_factory=list)
    related_classes: list[str] = field(default_factory=list)
    mating_plane: str | None = None

    def to_dict(self) -> dict:
        return {
            "module": self.module,
            "name": self.name,
            "fqn": self.fqn,
            "doc": self.doc,
            "constructors": [c.to_dict() for c in self.constructors],
            "result_accessor": self.result_accessor,
            "capabilities": list(self.capabilities),
            "design": self.design,
            "assembly_members": list(self.assembly_members),
            "related_classes": list(self.related_classes),
            "mating_plane": self.mating_plane,
        }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def extract_classes(
    roots: list[Path],
    exclude: Iterable[Path] | None = None,
) -> list[ClassRecord]:
    """Walk *roots* and return discovered class records.

    Each root is treated as a directory; ``*.py`` files beneath it are
    parsed with ``ast.parse``. The repo root (used to compute the dotted
    module path) is inferred as the parent of the first root — for the
    standard call ``extract_classes([Path("vibe_cading"), Path("parts")])``
    this resolves to the current working directory, which the CLI sets to
    the repo root.

    *exclude* is an optional iterable of directories whose subtree is
    skipped during the walk (default ``None`` = no exclusions, so every
    existing caller keeps its full coverage). Unlike ``experiments/``,
    which is excluded simply by being *absent* from ``roots``, a subtree
    such as ``vibe_cading/mcp/`` or ``vibe_cading/geometry/`` lives *inside*
    the walked ``vibe_cading`` root and cannot be omitted that way — it
    needs this explicit seam.

    Uses a two-pass pure-stdlib AST walk so cross-module intra-repo base
    classes (e.g. ``HelicalGear(SpurGear)``) resolve accurately for
    ``capabilities`` and ``result_accessor`` with zero runtime imports.

    Records are returned in deterministic order (FQN ascending) so the
    JSON output is stable across runs and platforms.
    """
    records: list[ClassRecord] = []
    seen_fqns: set[str] = set()

    # Resolve the excluded directories once so the per-file membership test
    # below compares fully-resolved ``Path.parents`` against fully-resolved
    # exclude dirs (``py_path`` is itself resolved via ``root.resolve()``).
    resolved_exclude = [Path(p).resolve() for p in (exclude or ())]

    # Pass 1: parse all eligible files and build a repo-wide class index
    # ``{fqn: (class_node, module_name, import_map)}`` for cross-module AST
    # inheritance resolution (schema 1.2).
    parsed_modules: list[tuple[str, ast.Module, dict[str, str]]] = []
    class_index: dict[str, tuple[ast.ClassDef, str, dict[str, str]]] = {}

    for root in roots:
        root = root.resolve()
        repo_root = root.parent
        for py_path in sorted(root.rglob("*.py")):
            if "__pycache__" in py_path.parts:
                continue
            if any(excl in py_path.parents for excl in resolved_exclude):
                continue
            module = _module_path(py_path, repo_root)
            is_package = py_path.stem == "__init__"
            try:
                tree = ast.parse(py_path.read_text(encoding="utf-8"))
            except SyntaxError as exc:
                print(
                    f"[engine_api] skipped {py_path}: {exc}",
                    file=sys.stderr,
                )
                continue
            import_map = _build_import_map(tree, module, is_package=is_package)
            parsed_modules.append((module, tree, import_map))
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    class_index.setdefault(
                        f"{module}.{node.name}",
                        (node, module, import_map),
                    )

    # Pass 2: emit ClassRecords using the complete cross-module class index.
    record_ast_meta: dict[str, tuple[ast.ClassDef, str, dict[str, str]]] = {}
    for module, tree, import_map in parsed_modules:
        local_classes: dict[str, ast.ClassDef] = {
            n.name: n for n in tree.body if isinstance(n, ast.ClassDef)
        }
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            if not _is_discoverable(node):
                continue
            record = _build_class_record(
                node,
                module=module,
                local_classes=local_classes,
                module_tree=tree,
                class_index=class_index,
                import_map=import_map,
            )
            if not record.constructors:
                continue
            if record.fqn in seen_fqns:
                continue
            seen_fqns.add(record.fqn)
            record_ast_meta[record.fqn] = (node, module, import_map)
            records.append(record)

    records.sort(key=lambda r: r.fqn)

    # Pass 3 (Schema 1.4): populate ``assembly_members``, ``mating_plane``,
    # and auto-inverted / symmetrized ``related_classes`` across the catalog.
    _populate_relations_pass3(
        records=records,
        parsed_modules=parsed_modules,
        record_ast_meta=record_ast_meta,
    )
    return records


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _module_path(py_path: Path, repo_root: Path) -> str:
    """Convert a file path under *repo_root* to a dotted module path."""
    rel = py_path.relative_to(repo_root)
    parts = list(rel.with_suffix("").parts)
    # ``foo/__init__.py`` -> ``foo`` (drop trailing ``__init__``).
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _is_discoverable(node: ast.ClassDef) -> bool:
    """Apply the discovery rule (brief §3)."""
    if node.name.startswith("_"):
        return False
    # Exclude classes whose declared base reads as ``ABC`` or ``abc.ABC``.
    # Mirror exclusion for ``typing.Protocol`` (PEP 544 structural-typing
    # contracts) — Phase 5 introduces ``ScrewProtocol`` / ``NutProtocol`` /
    # ``JointProtocol`` / ``CutterProtocol`` as contract-only types; they
    # are never instantiated, declare no constructor, and must NOT leak
    # into the engine_api wire JSON (gate test asserts zero ``*Protocol``
    # leaks).  CPython sets a private ``_is_protocol = True`` attribute on
    # Protocol subclasses at runtime, but the extractor walks AST without
    # importing modules, so we identify protocols by inspecting their
    # declared bases instead.
    for base in node.bases:
        if _base_is_abc(base):
            return False
        if _base_is_protocol(base):
            return False
    # Exclude classes that declare any ``@abstractmethod`` method. This
    # also catches ABCs that subclass ``object`` but use the decorator
    # directly — belt-and-braces per brief §2.
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _has_decorator(child, "abstractmethod"):
                return False
    return True


def _base_is_abc(base: ast.expr) -> bool:
    """True if a class base node reads as ``ABC`` or ``abc.ABC``."""
    if isinstance(base, ast.Name) and base.id == "ABC":
        return True
    if (
        isinstance(base, ast.Attribute)
        and base.attr == "ABC"
        and isinstance(base.value, ast.Name)
        and base.value.id == "abc"
    ):
        return True
    return False


def _base_is_protocol(base: ast.expr) -> bool:
    """True if a class base node reads as ``Protocol`` or ``typing.Protocol``.

    Matches both forms commonly seen in this codebase: bare
    ``class Foo(Protocol):`` (when the user has done
    ``from typing import Protocol``) and the qualified
    ``class Foo(typing.Protocol):`` form.  Mirrors the AST shape of
    ``_base_is_abc`` so the two exclusions stay symmetric.
    """
    if isinstance(base, ast.Name) and base.id == "Protocol":
        return True
    if (
        isinstance(base, ast.Attribute)
        and base.attr == "Protocol"
        and isinstance(base.value, ast.Name)
        and base.value.id == "typing"
    ):
        return True
    return False


def _has_decorator(func: ast.FunctionDef | ast.AsyncFunctionDef, name: str) -> bool:
    """True if *func* carries a decorator with the bare *name*.

    Matches both ``@name`` and ``@module.name`` forms so e.g.
    ``@abc.abstractmethod`` is detected as well as ``@abstractmethod``.
    """
    for dec in func.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        if isinstance(target, ast.Name) and target.id == name:
            return True
        if isinstance(target, ast.Attribute) and target.attr == name:
            return True
    return False


def _build_class_record(
    node: ast.ClassDef,
    *,
    module: str,
    local_classes: dict[str, ast.ClassDef] | None = None,
    module_tree: ast.Module | None = None,
    class_index: dict[str, tuple[ast.ClassDef, str, dict[str, str]]] | None = None,
    import_map: dict[str, str] | None = None,
) -> ClassRecord:
    fqn = f"{module}.{node.name}"
    constructors = _collect_constructors(
        node, local_classes=local_classes or {}, module_tree=module_tree,
    )
    resolved_imports = (
        import_map
        if import_map is not None
        else (_build_import_map(module_tree, module) if module_tree is not None else {})
    )
    resolved_index = class_index
    if resolved_index is None:
        resolved_index = {
            f"{module}.{cls_name}": (cls_node, module, resolved_imports)
            for cls_name, cls_node in (local_classes or {}).items()
        }
        resolved_index.setdefault(fqn, (node, module, resolved_imports))

    capabilities = _capabilities_for_class(
        node,
        module=module,
        import_map=resolved_imports,
        class_index=resolved_index,
    )
    design = _extract_design_spec(node, module_tree=module_tree)
    return ClassRecord(
        module=module,
        name=node.name,
        fqn=fqn,
        doc=ast.get_docstring(node),
        constructors=constructors,
        result_accessor=_result_accessor_for_capabilities(capabilities),
        capabilities=capabilities,
        design=design,
    )


def _collect_constructors(
    node: ast.ClassDef,
    *,
    local_classes: dict[str, ast.ClassDef],
    module_tree: ast.Module | None = None,
) -> list[Constructor]:
    """Walk the class body and gather constructors.

    Order: ``__init__`` first (whether literal or synthesized from a
    ``@dataclass`` decorator), then public classmethods in source order.
    If the class defines neither and is not a dataclass, fall back to
    inheriting constructors from a same-module ancestor (one level deep
    is sufficient for current usage; multi-level chains would loop here
    via the recursive call).
    """
    constructors: list[Constructor] = []
    has_explicit_init = False

    for child in node.body:
        if not isinstance(child, ast.FunctionDef):
            continue
        if child.name == "__init__":
            constructors.append(
                _build_constructor(
                    child, kind="init",
                    module_tree=module_tree, class_name=node.name,
                )
            )
            has_explicit_init = True
            continue
        if child.name.startswith("_"):
            continue
        # ``demo`` is a preview-only convention surfaced by ``--demo`` on
        # ``render_png.py`` / ``render_3d.py`` / ``preview.py`` — see
        # ``vibe/references/viewer-and-demos.md``.  It is not
        # a class constructor and MUST be excluded from the engine_api wire
        # contract so the post-Wave-B sweep keeps the JSON byte-identical
        # vs. pre-sweep output.
        if child.name == "demo":
            continue
        if _has_decorator(child, "classmethod"):
            constructors.append(
                _build_constructor(
                    child, kind="classmethod",
                    module_tree=module_tree, class_name=node.name,
                )
            )

    # Synthesize an init for ``@dataclass`` decorated classes that do not
    # define one explicitly. The dataclass decorator generates
    # ``__init__`` at class-creation time from the annotated class-body
    # fields; the extractor mirrors that here so the JSON artifact still
    # describes a callable signature. The synthesized record is prepended
    # so "init first" ordering holds.
    if not has_explicit_init and _is_dataclass(node):
        synthetic = _synthesize_dataclass_init(node, module_tree=module_tree)
        if synthetic is not None:
            constructors.insert(0, synthetic)
            has_explicit_init = True

    if constructors:
        # The class has at least one own constructor (an ``__init__`` and/or
        # public classmethods).  If it defines public classmethods but NO
        # own/synthesized ``__init__``, it still *inherits* the ancestor's
        # ``__init__`` at runtime — and that inherited ``__init__`` is a real
        # callable signature consumers rely on.  Pull it from the same-module
        # ancestor and prepend it so "init first" ordering holds.
        #
        # Why this matters: ``MetricNylocNut`` defines only a ``from_size``
        # classmethod override (added in schema 1.1 to advertise its own size
        # enum) but inherits ``MetricHexNut.__init__``.  Without this branch,
        # adding the override would silently DROP the inherited ``__init__``
        # from the wire record (it was present in schema 1.0), violating the
        # additive-only contract.  This keeps the emitted constructor set
        # faithful to what the class actually exposes.
        if not has_explicit_init:
            inherited_init = _inherited_init_from_ancestor(
                node, local_classes=local_classes, module_tree=module_tree,
            )
            if inherited_init is not None:
                constructors.insert(0, inherited_init)
        return constructors

    # Inherit ALL constructors from a same-module ancestor when the class
    # has no own constructors at all. We look up bases by bare name;
    # ``ast.Attribute`` bases (e.g. ``foo.BaseClass``) are not resolved —
    # that requires import graph walking which v1 does not implement.
    # ``module_tree`` flows through so an inherited ``Literal`` param resolves
    # its ``_VALUE_DOC`` gloss against the (same) module's AST keyed by the
    # ancestor's class name.
    for base in node.bases:
        if isinstance(base, ast.Name) and base.id in local_classes:
            ancestor = local_classes[base.id]
            inherited = _collect_constructors(
                ancestor, local_classes=local_classes, module_tree=module_tree,
            )
            if inherited:
                return inherited
    return []


def _inherited_init_from_ancestor(
    node: ast.ClassDef,
    *,
    local_classes: dict[str, ast.ClassDef],
    module_tree: ast.Module | None = None,
) -> Constructor | None:
    """Return the ``__init__`` Constructor inherited from a same-module ancestor.

    Used when a subclass defines public classmethods but no own ``__init__``
    so the runtime-inherited ``__init__`` is not dropped from the wire
    record.  Resolves bare-name bases only (same one-level same-module scope
    as the full-inheritance fallback); returns ``None`` if no ancestor
    contributes an ``__init__``.
    """
    for base in node.bases:
        if not (isinstance(base, ast.Name) and base.id in local_classes):
            continue
        ancestor = local_classes[base.id]
        inherited = _collect_constructors(
            ancestor, local_classes=local_classes, module_tree=module_tree,
        )
        for ctor in inherited:
            if ctor.kind == "init":
                return ctor
    return None


def _build_constructor(
    func: ast.FunctionDef,
    *,
    kind: str,
    module_tree: ast.Module | None = None,
    class_name: str | None = None,
) -> Constructor:
    return Constructor(
        kind=kind,
        name=func.name,
        doc=ast.get_docstring(func),
        params=_extract_params(
            func, kind=kind,
            module_tree=module_tree, class_name=class_name,
        ),
    )


def _extract_params(
    func: ast.FunctionDef,
    *,
    kind: str,
    module_tree: ast.Module | None = None,
    class_name: str | None = None,
) -> list[Param]:
    """Extract positional-or-keyword parameters from *func*.

    Skips the leading ``self`` (init) or ``cls`` (classmethod). Defaults
    are right-aligned per Python semantics: an N-arg function with K
    defaults has them apply to the last K args.

    ``*args`` / ``**kwargs`` are intentionally ignored — the schema
    targets concrete user-facing parameters, and no current model uses
    var-args in a public constructor.

    ``module_tree`` / ``class_name`` are threaded through so a
    ``Literal``-annotated param can resolve its co-located ``_VALUE_DOC``
    gloss (schema 1.1, design §D5).  Both may be ``None`` (e.g. the
    synthetic-dataclass twin passes its own context) — in which case no
    ``value_doc`` is attached.
    """
    # ``func.args.kwonlyargs`` is intentionally out of scope for v1 — no
    # current model exposes keyword-only constructor params.
    # TODO: revisit if a future model needs them; will require pairing
    # against ``func.args.kw_defaults`` (which uses None as a sentinel
    # for "no default", not "default is None") and emitting them after
    # the positional-or-keyword params here.
    args = list(func.args.args)
    if args:
        leading = args[0].arg
        if (kind == "init" and leading == "self") or (
            kind == "classmethod" and leading == "cls"
        ):
            args = args[1:]

    defaults = list(func.args.defaults)
    # Right-align defaults onto the tail of args.
    n_required = len(args) - len(defaults)
    paired: list[tuple[ast.arg, ast.expr | None]] = []
    for idx, arg in enumerate(args):
        if idx < n_required:
            paired.append((arg, None))
        else:
            paired.append((arg, defaults[idx - n_required]))

    out: list[Param] = []
    for arg, default in paired:
        # ``_split_literal`` intercepts a ``Literal[...]`` subscript before
        # the historical ``ast.unparse`` so the 1.0 ``type`` contract is
        # preserved (``"str"``, not ``"Literal[...]"``) and the member set
        # surfaces as ``allowed_values`` (schema 1.1, design §D1).  A
        # non-``Literal`` annotation round-trips byte-identically.
        type_str, allowed_values = _split_literal(arg.annotation)
        value_doc = (
            _value_doc_for(module_tree, class_name, arg.arg)
            if allowed_values is not None
            else None
        )
        if default is None:
            out.append(
                Param(
                    name=arg.arg,
                    type=type_str,
                    required=True,
                    default=None,
                    units=_units_for_param(arg.arg),
                    allowed_values=allowed_values,
                    value_doc=value_doc,
                )
            )
        else:
            out.append(
                Param(
                    name=arg.arg,
                    type=type_str,
                    required=False,
                    default=ast.unparse(default),
                    units=_units_for_param(arg.arg),
                    allowed_values=allowed_values,
                    value_doc=value_doc,
                )
            )
    return out


def _is_dataclass(node: ast.ClassDef) -> bool:
    """True if *node* is decorated with ``@dataclass`` (any import form)."""
    for dec in node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        if isinstance(target, ast.Name) and target.id == "dataclass":
            return True
        if isinstance(target, ast.Attribute) and target.attr == "dataclass":
            return True
    return False


def _synthesize_dataclass_init(
    node: ast.ClassDef,
    *,
    module_tree: ast.Module | None = None,
) -> Constructor | None:
    """Build a synthetic ``__init__`` constructor from dataclass fields.

    Reads class-body ``AnnAssign`` nodes (annotated assignments) which is
    how ``@dataclass`` collects fields. ``ClassVar`` and assignments
    without annotations are ignored. A field with a default value (RHS of
    the AnnAssign) is emitted as optional; one without becomes required.

    A ``Literal``-annotated dataclass field surfaces its member set as
    ``allowed_values`` via the same ``_split_literal`` interception used
    by ``_extract_params`` (schema 1.1).  No in-scope Coverage-list class
    is a synthesized ``@dataclass`` — every in-scope param flows through
    ``_extract_params`` — so this wiring changes zero in-scope wire bytes
    today; it is here for uniformity / future-proofing and is exercised
    only by the dedicated synthetic fixture in the test suite (design T9d).
    """
    params: list[Param] = []
    for child in node.body:
        if not isinstance(child, ast.AnnAssign):
            continue
        if not isinstance(child.target, ast.Name):
            continue
        # Skip ClassVar / private fields.
        if _is_classvar(child.annotation):
            continue
        name = child.target.id
        if name.startswith("_"):
            continue
        type_str, allowed_values = _split_literal(child.annotation)
        value_doc = (
            _value_doc_for(module_tree, node.name, name)
            if allowed_values is not None
            else None
        )
        if child.value is None:
            params.append(
                Param(
                    name=name,
                    type=type_str,
                    required=True,
                    default=None,
                    units=_units_for_param(name),
                    allowed_values=allowed_values,
                    value_doc=value_doc,
                )
            )
        else:
            params.append(
                Param(
                    name=name,
                    type=type_str,
                    required=False,
                    default=ast.unparse(child.value),
                    units=_units_for_param(name),
                    allowed_values=allowed_values,
                    value_doc=value_doc,
                )
            )
    if not params:
        return None
    return Constructor(
        kind="init",
        name="__init__",
        doc=None,
        params=params,
    )


def _is_classvar(annotation: ast.expr | None) -> bool:
    """True if *annotation* reads as ``ClassVar[...]`` / ``typing.ClassVar``."""
    if annotation is None:
        return False
    target = annotation
    if isinstance(target, ast.Subscript):
        target = target.value
    if isinstance(target, ast.Name) and target.id == "ClassVar":
        return True
    if isinstance(target, ast.Attribute) and target.attr == "ClassVar":
        return True
    return False


def _is_literal_subscript(annotation: ast.expr | None) -> bool:
    """True if *annotation* reads as ``Literal[...]`` / ``typing.Literal[...]``.

    Mirrors the AST shape used by ``_is_classvar`` / ``_base_is_abc`` /
    ``_base_is_protocol`` so the convention stays consistent across the
    extractor.  Matches both the bare ``Literal`` (after
    ``from typing import Literal``) and the qualified ``typing.Literal``
    subscript forms.  ``ast.parse`` produces a real ``Subscript`` node for
    a ``Literal[...]`` annotation regardless of
    ``from __future__ import annotations`` — PEP 563 stringification
    affects only runtime ``__annotations__``, never the parse tree walked
    here.
    """
    if annotation is None or not isinstance(annotation, ast.Subscript):
        return False
    value = annotation.value
    if isinstance(value, ast.Name) and value.id == "Literal":
        return True
    if (
        isinstance(value, ast.Attribute)
        and value.attr == "Literal"
        and isinstance(value.value, ast.Name)
        and value.value.id == "typing"
    ):
        return True
    return False


def _literal_members(annotation: ast.Subscript) -> list:
    """Return the ordered member values of a ``Literal[...]`` subscript.

    A multi-member literal's slice is an ``ast.Tuple`` of ``ast.Constant``;
    a single-member literal's slice is a bare ``ast.Constant``.  Member
    values are collected in source-declaration order.  A non-constant
    slice element (e.g. ``Literal[SOME_VAR]``) is a producer bug — fail
    loudly rather than emit a silently-wrong enum.
    """
    node = annotation.slice
    elements = node.elts if isinstance(node, ast.Tuple) else [node]
    members: list = []
    for elt in elements:
        if not isinstance(elt, ast.Constant):
            raise ValueError(
                "engine_api: Literal[...] members must be constants; got "
                f"{ast.dump(elt)}"
            )
        members.append(elt.value)
    return members


def _literal_base_type(members: list) -> str:
    """Return the JSON-runtime base type of a ``Literal``'s members.

    ``"str"`` iff every member is a Python ``str`` (the entire 1.1
    in-scope enum surface is all-string).  A future numeric enum would
    return ``"int"`` / ``"float"`` — the mapping generalizes without a
    wire-format change.  Returns the unparsed annotation only for the
    all-same-type cases the schema supports; mixed-type literals are out
    of scope and fall back to ``"str"`` only when truly all-string.
    """
    if members and all(isinstance(m, str) for m in members):
        return "str"
    if members and all(isinstance(m, bool) for m in members):
        # ``bool`` is a subclass of ``int`` — check it before ``int``.
        return "bool"
    if members and all(isinstance(m, int) for m in members):
        return "int"
    if members and all(isinstance(m, float) for m in members):
        return "float"
    # Mixed-type or empty literal — out of scope for the 1.1 schema; the
    # caller should never reach here for an in-scope site.  Fall back to a
    # neutral type string so the artifact stays serializable.
    return "str"


def _split_literal(annotation: ast.expr | None) -> tuple[str, list | None]:
    """Map a parameter annotation to ``(type_str, allowed_values)``.

    A ``Literal[...]`` annotation yields the *base runtime type* of its
    members as ``type_str`` (NOT ``"Literal[...]"`` — preserving the 1.0
    ``type`` contract so no 1.0 consumer sees a retype) plus the ordered
    list of member values.  Any other annotation is unparsed verbatim
    with ``allowed_values = None`` — byte-identical behaviour to the
    pre-1.1 ``ast.unparse(annotation)`` path.
    """
    if annotation is None:
        return "Any", None
    if _is_literal_subscript(annotation):
        members = _literal_members(annotation)
        return _literal_base_type(members), members
    return ast.unparse(annotation), None


def _parse_value_doc_assign(node: ast.Dict) -> dict:
    """Parse a ``_VALUE_DOC`` dict-literal AST into a nested str dict.

    Expects ``{"<Class>.<param>": {value: gloss, ...}, ...}`` where every
    key and gloss is a constant ``str``.  A non-constant key, a non-dict
    inner value, or a non-constant gloss is a producer bug — fail loudly
    rather than silently drop a gloss (design §D5).
    """
    result: dict[str, dict[str, str]] = {}
    for outer_key, outer_val in zip(node.keys, node.values):
        if not (isinstance(outer_key, ast.Constant) and isinstance(outer_key.value, str)):
            raise ValueError(
                "engine_api: _VALUE_DOC keys must be constant strings; got "
                f"{ast.dump(outer_key) if outer_key is not None else 'None'}"
            )
        if not isinstance(outer_val, ast.Dict):
            raise ValueError(
                f"engine_api: _VALUE_DOC['{outer_key.value}'] must be a dict literal"
            )
        inner: dict[str, str] = {}
        for k, v in zip(outer_val.keys, outer_val.values):
            if not (isinstance(k, ast.Constant) and isinstance(k.value, str)):
                raise ValueError(
                    f"engine_api: _VALUE_DOC['{outer_key.value}'] keys must be "
                    "constant strings"
                )
            if not (isinstance(v, ast.Constant) and isinstance(v.value, str)):
                raise ValueError(
                    f"engine_api: _VALUE_DOC['{outer_key.value}']['{k.value}'] "
                    "gloss must be a constant string"
                )
            inner[k.value] = v.value
        result[outer_key.value] = inner
    return result


def _value_doc_for(
    module_tree: ast.Module | None,
    class_name: str | None,
    param_name: str,
) -> dict | None:
    """Resolve a co-located ``_VALUE_DOC`` gloss for ``<class>.<param>``.

    Reads a top-level ``_VALUE_DOC`` ``Assign`` from *module_tree* (pure
    same-module AST — no import, no cross-file graph) and returns
    ``_VALUE_DOC.get(f"{class_name}.{param_name}")`` or ``None``.  Returns
    ``None`` when no module tree / class name is available, or the module
    declares no ``_VALUE_DOC`` (design §D5).
    """
    if module_tree is None or class_name is None:
        return None
    for stmt in module_tree.body:
        if not isinstance(stmt, ast.Assign):
            continue
        targets = stmt.targets
        if not any(
            isinstance(t, ast.Name) and t.id == "_VALUE_DOC" for t in targets
        ):
            continue
        if not isinstance(stmt.value, ast.Dict):
            raise ValueError(
                "engine_api: _VALUE_DOC must be assigned a dict literal"
            )
        mapping = _parse_value_doc_assign(stmt.value)
        return mapping.get(f"{class_name}.{param_name}")
    return None


def _units_for_param(name: str) -> str | None:
    """Suffix-inferred unit per brief §9.1.

    Resolution order: angle (bare or ``_angle``-suffix) → bare-name table
    (``_MM_BARE_NAMES``) → mm-suffix table (``_MM_SUFFIXES``) → ``None``.
    """
    if name == "angle" or name.endswith("_angle"):
        return "deg"
    if name in _MM_BARE_NAMES:
        return "mm"
    for suffix in _MM_SUFFIXES:
        if name.endswith(suffix):
            return "mm"
    return None


def _build_import_map(
    tree: ast.Module,
    module: str,
    *,
    is_package: bool = False,
) -> dict[str, str]:
    """Map top-level imported local names in *tree* to dotted target FQNs."""
    mapping: dict[str, str] = {}
    pkg_parts = module.split(".") if is_package else module.split(".")[:-1]

    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                if alias.asname:
                    mapping[alias.asname] = alias.name
                else:
                    top = alias.name.split(".")[0]
                    mapping[top] = top
                    mapping[alias.name] = alias.name
        elif isinstance(stmt, ast.ImportFrom):
            if stmt.level == 0:
                base_mod = stmt.module or ""
            else:
                up = stmt.level - 1
                if up > len(pkg_parts):
                    continue
                prefix = pkg_parts[: len(pkg_parts) - up]
                base_parts = prefix + ([stmt.module] if stmt.module else [])
                base_mod = ".".join(p for p in base_parts if p)
            for alias in stmt.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                mapping[local] = f"{base_mod}.{alias.name}" if base_mod else alias.name
    return mapping


def _dotted_name(expr: ast.expr) -> list[str] | None:
    """Return dotted name segments for ``ast.Name`` / ``ast.Attribute`` chains."""
    parts: list[str] = []
    cur: ast.expr = expr
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        parts.reverse()
        return parts
    return None


def _resolve_base_fqn(
    base: ast.expr,
    *,
    module: str,
    import_map: dict[str, str],
    class_index: dict[str, tuple[ast.ClassDef, str, dict[str, str]]],
) -> str | None:
    """Resolve an AST class base expression to an indexed intra-repo FQN."""
    if isinstance(base, ast.Name):
        local_fqn = f"{module}.{base.id}"
        if local_fqn in class_index:
            return local_fqn
        target = import_map.get(base.id)
        if target and target in class_index:
            return target
        return None

    parts = _dotted_name(base)
    if not parts:
        return None
    full = ".".join(parts)
    if full in class_index:
        return full
    head = import_map.get(parts[0])
    if head:
        candidate = ".".join([head, *parts[1:]])
        if candidate in class_index:
            return candidate
    return None


def _assigns_self_solid(func: ast.FunctionDef) -> bool:
    """True if *func* assigns ``self.solid = ...`` directly in its body."""
    stack: list[ast.AST] = list(func.body)
    while stack:
        stmt = stack.pop()
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and target.attr == "solid"
                    and isinstance(target.value, ast.Name)
                    and target.value.id == "self"
                ):
                    return True
        elif isinstance(stmt, ast.AnnAssign):
            target = stmt.target
            if (
                isinstance(target, ast.Attribute)
                and target.attr == "solid"
                and isinstance(target.value, ast.Name)
                and target.value.id == "self"
            ):
                return True
        stack.extend(ast.iter_child_nodes(stmt))
    return False


def _capabilities_for_class(
    node: ast.ClassDef,
    *,
    module: str,
    import_map: dict[str, str],
    class_index: dict[str, tuple[ast.ClassDef, str, dict[str, str]]],
) -> list[str]:
    """Compute canonical Schema 1.4 capability list walking intra-repo ancestors."""
    found: set[str] = set()
    start_fqn = f"{module}.{node.name}"
    visited: set[str] = {start_fqn}
    queue: list[tuple[ast.ClassDef, str, dict[str, str]]] = [
        (node, module, import_map),
    ]

    while queue:
        cls_node, cls_mod, cls_imports = queue.pop(0)
        for child in cls_node.body:
            if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if _has_decorator(child, "abstractmethod"):
                continue
            if child.name == "solid" and _has_decorator(child, "property"):
                found.add("solid")
            elif child.name == "to_cutter":
                found.add("cutter")
            elif child.name == "male":
                found.add("male")
            elif child.name == "assembly_pieces":
                found.add("assembly")
            elif child.name == "__init__" and isinstance(child, ast.FunctionDef):
                if _assigns_self_solid(child):
                    found.add("solid")

        for base in cls_node.bases:
            base_fqn = _resolve_base_fqn(
                base,
                module=cls_mod,
                import_map=cls_imports,
                class_index=class_index,
            )
            if base_fqn is not None and base_fqn not in visited:
                visited.add(base_fqn)
                queue.append(class_index[base_fqn])

    return [cap for cap in _CAPABILITY_ORDER if cap in found]


def _result_accessor_for_capabilities(capabilities: list[str]) -> str | None:
    """Derive ``result_accessor`` strictly from Schema 1.4 ``capabilities``."""
    if "solid" in capabilities:
        return ".solid"
    if "cutter" in capabilities:
        return ".to_cutter()"
    if "male" in capabilities:
        return ".male()"
    if "assembly" in capabilities:
        return ".assembly_pieces()"
    return None


# ---------------------------------------------------------------------------
# Schema 1.3 — pure-AST static extraction of ``DESIGN = DesignSpec(...)``
# ---------------------------------------------------------------------------

_SENTINEL_BAD = object()


def _call_short_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _bind_call_args(
    call: ast.Call,
    field_order: tuple[str, ...],
    defaults: dict[str, object],
) -> dict[str, object] | None:
    """Bind positional and keyword AST expressions onto a fixed dataclass field order."""
    if len(call.args) > len(field_order):
        return None
    bound: dict[str, object] = {}
    for idx, expr in enumerate(call.args):
        bound[field_order[idx]] = expr
    valid_fields = set(field_order)
    for kw in call.keywords:
        if kw.arg is None or kw.arg not in valid_fields or kw.arg in bound:
            return None
        bound[kw.arg] = kw.value
    for name in field_order:
        if name not in bound:
            if name not in defaults:
                return None
            bound[name] = defaults[name]
    return bound


def _eval_primitive(expr: object) -> object:
    """Evaluate a pure-literal AST node (or already-materialized default value)."""
    if not isinstance(expr, ast.AST):
        return expr
    if isinstance(expr, ast.Constant):
        if isinstance(expr.value, (str, int, float, bool)) or expr.value is None:
            return expr.value
        return _SENTINEL_BAD
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, (ast.UAdd, ast.USub)):
        inner = _eval_primitive(expr.operand)
        if inner is _SENTINEL_BAD or isinstance(inner, bool) or not isinstance(inner, (int, float)):
            return _SENTINEL_BAD
        return -inner if isinstance(expr.op, ast.USub) else +inner
    if isinstance(expr, (ast.Tuple, ast.List)):
        items: list[object] = []
        for elt in expr.elts:
            val = _eval_primitive(elt)
            if val is _SENTINEL_BAD:
                return _SENTINEL_BAD
            items.append(val)
        return tuple(items) if isinstance(expr, ast.Tuple) else items
    return _SENTINEL_BAD


def _eval_pair_mapping(expr: object) -> dict | None | object:
    """Convert an AST tuple of ``(str, val)`` pairs (or ``None``) into a plain dict."""
    if expr is None:
        return None
    raw = _eval_primitive(expr)
    if raw is None:
        return None
    if raw is _SENTINEL_BAD or not isinstance(raw, tuple):
        return _SENTINEL_BAD
    out: dict = {}
    for pair in raw:
        if not isinstance(pair, tuple) or len(pair) != 2 or not isinstance(pair[0], str):
            return _SENTINEL_BAD
        out[pair[0]] = pair[1]
    return out


def _eval_asset_ref(node: ast.expr) -> dict | None:
    if not isinstance(node, ast.Call) or _call_short_name(node) != "AssetRef":
        return None
    fields = (
        "id", "filename", "sha256", "spdx_license", "redistribution_mode",
        "origin_url", "attribution", "allows_derivatives", "units", "size_bytes",
    )
    defaults: dict[str, object] = {
        "origin_url": None,
        "attribution": "",
        "allows_derivatives": None,
        "units": "mm",
        "size_bytes": None,
    }
    bound = _bind_call_args(node, fields, defaults)
    if bound is None:
        return None
    out: dict = {}
    for k in fields:
        val = _eval_primitive(bound[k])
        if val is _SENTINEL_BAD:
            return None
        out[k] = val
    return out


def _eval_callout_anchor(node: ast.expr) -> dict | None:
    if not isinstance(node, ast.Call) or _call_short_name(node) != "CalloutAnchor":
        return None
    fields = ("param_name", "point", "normal", "label")
    defaults: dict[str, object] = {"label": ""}
    bound = _bind_call_args(node, fields, defaults)
    if bound is None:
        return None
    param_name = _eval_primitive(bound["param_name"])
    point = _eval_primitive(bound["point"])
    normal = _eval_primitive(bound["normal"])
    label = _eval_primitive(bound["label"])
    if (
        not isinstance(param_name, str)
        or not isinstance(label, str)
        or not isinstance(point, tuple)
        or len(point) != 3
        or not isinstance(normal, tuple)
        or len(normal) != 3
    ):
        return None
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in (*point, *normal)):
        return None
    return {
        "param_name": param_name,
        "point": [float(x) for x in point],
        "normal": [float(x) for x in normal],
        "label": label,
    }


def _eval_param_spec(node: ast.expr) -> dict | None:
    if not isinstance(node, ast.Call) or _call_short_name(node) != "ParamSpec":
        return None
    fields = (
        "name", "type", "default", "label",
        "unit", "min", "max", "step",
        "choices", "choice_labels", "max_length",
        "group", "advanced", "description",
    )
    defaults: dict[str, object] = {
        "unit": None,
        "min": None,
        "max": None,
        "step": None,
        "choices": None,
        "choice_labels": None,
        "max_length": None,
        "group": "General",
        "advanced": False,
        "description": "",
    }
    bound = _bind_call_args(node, fields, defaults)
    if bound is None:
        return None
    vals: dict[str, object] = {}
    for k in fields:
        if k == "choice_labels":
            cl = _eval_pair_mapping(bound[k])
            if cl is _SENTINEL_BAD:
                return None
            vals[k] = cl
        else:
            v = _eval_primitive(bound[k])
            if v is _SENTINEL_BAD:
                return None
            vals[k] = v

    if vals["type"] == "float" and type(vals["default"]) is int:
        vals["default"] = float(vals["default"])
    if vals["choices"] is not None:
        if not isinstance(vals["choices"], tuple):
            return None
        vals["choices"] = list(vals["choices"])

    return {
        "name": vals["name"],
        "type": vals["type"],
        "default": vals["default"],
        "label": vals["label"],
        "unit": vals["unit"],
        "min": vals["min"],
        "max": vals["max"],
        "step": vals["step"],
        "choices": vals["choices"],
        "choice_labels": vals["choice_labels"],
        "max_length": vals["max_length"],
        "group": vals["group"],
        "advanced": vals["advanced"],
        "description": vals["description"],
    }


def _eval_preset_spec(node: ast.expr) -> dict | None:
    if not isinstance(node, ast.Call) or _call_short_name(node) != "PresetSpec":
        return None
    fields = ("id", "label", "values", "description", "recommended_profile")
    defaults: dict[str, object] = {
        "description": "",
        "recommended_profile": None,
    }
    bound = _bind_call_args(node, fields, defaults)
    if bound is None:
        return None
    pid = _eval_primitive(bound["id"])
    label = _eval_primitive(bound["label"])
    values = _eval_pair_mapping(bound["values"])
    description = _eval_primitive(bound["description"])
    rec_profile = _eval_primitive(bound["recommended_profile"])
    if (
        pid is _SENTINEL_BAD
        or label is _SENTINEL_BAD
        or values is _SENTINEL_BAD
        or not isinstance(values, dict)
        or description is _SENTINEL_BAD
        or rec_profile is _SENTINEL_BAD
    ):
        return None
    return {
        "id": pid,
        "label": label,
        "values": values,
        "description": description,
        "recommended_profile": rec_profile,
    }


def _eval_design_meta(node: ast.expr) -> dict | None:
    if not isinstance(node, ast.Call) or _call_short_name(node) != "DesignMeta":
        return None
    fields = (
        "slug", "name", "version", "summary", "backend",
        "source_license", "instance_license", "print_rights",
        "visibility", "uses_profile", "coordinate_frame",
        "assets", "default_view", "callout_anchors",
    )
    defaults: dict[str, object] = {
        "visibility": "open",
        "uses_profile": None,
        "coordinate_frame": "cad_z_up_mm",
        "assets": (),
        "default_view": "iso_ne",
        "callout_anchors": (),
    }
    bound = _bind_call_args(node, fields, defaults)
    if bound is None:
        return None

    scalar_keys = (
        "slug", "name", "version", "summary", "backend",
        "visibility", "source_license", "instance_license", "print_rights",
        "uses_profile", "coordinate_frame", "default_view",
    )
    vals: dict[str, object] = {}
    for k in scalar_keys:
        v = _eval_primitive(bound[k])
        if v is _SENTINEL_BAD:
            return None
        vals[k] = v

    raw_assets = bound["assets"]
    assets_list: list[dict] = []
    if raw_assets != ():
        if not isinstance(raw_assets, ast.Tuple):
            return None
        for elt in raw_assets.elts:
            parsed_asset = _eval_asset_ref(elt)
            if parsed_asset is None:
                return None
            assets_list.append(parsed_asset)

    raw_anchors = bound["callout_anchors"]
    anchors_list: list[dict] = []
    if raw_anchors != ():
        if not isinstance(raw_anchors, ast.Tuple):
            return None
        for elt in raw_anchors.elts:
            parsed_anchor = _eval_callout_anchor(elt)
            if parsed_anchor is None:
                return None
            anchors_list.append(parsed_anchor)

    return {
        "slug": vals["slug"],
        "name": vals["name"],
        "version": vals["version"],
        "summary": vals["summary"],
        "backend": vals["backend"],
        "visibility": vals["visibility"],
        "source_license": vals["source_license"],
        "instance_license": vals["instance_license"],
        "print_rights": vals["print_rights"],
        "uses_profile": vals["uses_profile"],
        "coordinate_frame": vals["coordinate_frame"],
        "default_view": vals["default_view"],
        "assets": assets_list,
        "callout_anchors": anchors_list,
    }


def _eval_design_spec(node: ast.expr) -> dict | None:
    if not isinstance(node, ast.Call) or _call_short_name(node) != "DesignSpec":
        return None
    bound = _bind_call_args(node, ("meta", "params", "presets"), {"presets": ()})
    if bound is None:
        return None
    meta_expr = bound["meta"]
    if not isinstance(meta_expr, ast.expr):
        return None
    meta = _eval_design_meta(meta_expr)
    if meta is None:
        return None

    params_expr = bound["params"]
    if not isinstance(params_expr, ast.Tuple):
        return None
    params_list: list[dict] = []
    for elt in params_expr.elts:
        parsed_param = _eval_param_spec(elt)
        if parsed_param is None:
            return None
        params_list.append(parsed_param)

    presets_expr = bound["presets"]
    presets_list: list[dict] = []
    if presets_expr != ():
        if not isinstance(presets_expr, ast.Tuple):
            return None
        for elt in presets_expr.elts:
            parsed_preset = _eval_preset_spec(elt)
            if parsed_preset is None:
                return None
            presets_list.append(parsed_preset)

    return {
        "meta": meta,
        "params": params_list,
        "presets": presets_list,
    }


def _find_module_binding(module_tree: ast.Module | None, name: str) -> ast.expr | None:
    if module_tree is None:
        return None
    for stmt in module_tree.body:
        if isinstance(stmt, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == name for t in stmt.targets):
                return stmt.value
        elif isinstance(stmt, ast.AnnAssign):
            if isinstance(stmt.target, ast.Name) and stmt.target.id == name and stmt.value is not None:
                return stmt.value
    return None


def _extract_design_spec(
    node: ast.ClassDef,
    *,
    module_tree: ast.Module | None = None,
) -> dict | None:
    """Best-effort pure-AST extraction of static ``DESIGN = DesignSpec(...)``."""
    target_expr: ast.expr | None = None
    for stmt in node.body:
        if isinstance(stmt, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "DESIGN" for t in stmt.targets):
                target_expr = stmt.value
                break
        elif isinstance(stmt, ast.AnnAssign):
            if (
                isinstance(stmt.target, ast.Name)
                and stmt.target.id == "DESIGN"
                and stmt.value is not None
            ):
                target_expr = stmt.value
                break

    if target_expr is None:
        return None
    if isinstance(target_expr, ast.Name):
        resolved = _find_module_binding(module_tree, target_expr.id)
        if resolved is None:
            return None
        target_expr = resolved
    return _eval_design_spec(target_expr)


# ---------------------------------------------------------------------------
# Schema 1.4 — pure-AST ``assembly_members``, ``_API_RELATIONS``, and Pass 3
# ---------------------------------------------------------------------------


def _parse_api_relations_assign(
    node: ast.Dict,
    *,
    module: str,
) -> dict[str, dict[str, object]]:
    """Parse a module-level ``_API_RELATIONS`` dict literal strictly from AST constants.

    Expects::

        _API_RELATIONS = {
            "ClassName": {
                "assembly_members": ["MemberA", "MemberB"],
                "related_classes": ["SiblingClass"],
                "mating_plane": "Z=0 mating datum",
            },
        }

    Fails loudly with ``ValueError`` on malformed keys, types, dict unpacking,
    non-string constants, empty strings, or unknown subkeys.
    """
    result: dict[str, dict[str, object]] = {}
    for outer_key, outer_val in zip(node.keys, node.values):
        if not (
            isinstance(outer_key, ast.Constant)
            and isinstance(outer_key.value, str)
            and outer_key.value.strip()
        ):
            raise ValueError(
                f"engine_api: _API_RELATIONS keys in {module} must be non-empty "
                f"constant strings; got {ast.dump(outer_key) if outer_key is not None else 'None'}"
            )
        cls_key = outer_key.value
        if cls_key != cls_key.strip():
            raise ValueError(
                f"engine_api: _API_RELATIONS key {cls_key!r} in {module} must not "
                "have leading/trailing whitespace"
            )
        if cls_key in result:
            raise ValueError(
                f"engine_api: duplicate _API_RELATIONS key {cls_key!r} in {module}"
            )
        if not isinstance(outer_val, ast.Dict):
            raise ValueError(
                f"engine_api: _API_RELATIONS[{cls_key!r}] in {module} must be a dict literal"
            )

        entry: dict[str, object] = {}
        for inner_key, inner_val in zip(outer_val.keys, outer_val.values):
            if not (isinstance(inner_key, ast.Constant) and isinstance(inner_key.value, str)):
                raise ValueError(
                    f"engine_api: _API_RELATIONS[{cls_key!r}] subkeys in {module} "
                    "must be constant strings"
                )
            subkey = inner_key.value
            if subkey not in _API_RELATIONS_KEYS:
                raise ValueError(
                    f"engine_api: unknown _API_RELATIONS[{cls_key!r}] subkey {subkey!r} "
                    f"in {module} (allowed: {sorted(_API_RELATIONS_KEYS)})"
                )
            if subkey in entry:
                raise ValueError(
                    f"engine_api: duplicate _API_RELATIONS[{cls_key!r}][{subkey!r}] "
                    f"in {module}"
                )

            if subkey in ("assembly_members", "related_classes"):
                if not isinstance(inner_val, (ast.List, ast.Tuple)):
                    raise ValueError(
                        f"engine_api: _API_RELATIONS[{cls_key!r}][{subkey!r}] in {module} "
                        "must be a list or tuple literal of class-name strings"
                    )
                refs: list[str] = []
                for elt in inner_val.elts:
                    if not (
                        isinstance(elt, ast.Constant)
                        and isinstance(elt.value, str)
                        and elt.value.strip()
                    ):
                        raise ValueError(
                            f"engine_api: _API_RELATIONS[{cls_key!r}][{subkey!r}] entries "
                            f"in {module} must be non-empty constant strings; got {ast.dump(elt)}"
                        )
                    if elt.value != elt.value.strip():
                        raise ValueError(
                            f"engine_api: _API_RELATIONS[{cls_key!r}][{subkey!r}] entry "
                            f"{elt.value!r} in {module} must not have leading/trailing whitespace"
                        )
                    refs.append(elt.value)
                entry[subkey] = refs
            else:
                # mating_plane
                if not (
                    isinstance(inner_val, ast.Constant)
                    and isinstance(inner_val.value, str)
                    and inner_val.value.strip()
                ):
                    raise ValueError(
                        f"engine_api: _API_RELATIONS[{cls_key!r}]['mating_plane'] "
                        f"in {module} must be a non-empty constant string"
                    )
                entry[subkey] = inner_val.value.strip()

        result[cls_key] = entry
    return result


def _extract_module_api_relations(
    module_tree: ast.Module,
    *,
    module: str,
) -> dict[str, dict[str, object]]:
    """Read top-level ``_API_RELATIONS`` dict literal from *module_tree* (if present)."""
    found_val: ast.expr | None = None
    found_count = 0
    for stmt in module_tree.body:
        if isinstance(stmt, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "_API_RELATIONS" for t in stmt.targets):
                found_count += 1
                found_val = stmt.value
        elif isinstance(stmt, ast.AnnAssign):
            if isinstance(stmt.target, ast.Name) and stmt.target.id == "_API_RELATIONS":
                found_count += 1
                found_val = stmt.value

    if found_count == 0:
        return {}
    if found_count > 1:
        raise ValueError(
            f"engine_api: multiple _API_RELATIONS assignments in {module}"
        )
    if not isinstance(found_val, ast.Dict):
        raise ValueError(
            f"engine_api: _API_RELATIONS in {module} must be assigned a dict literal"
        )
    return _parse_api_relations_assign(found_val, module=module)


def _resolve_reexport_under_package(
    dotted_target: str,
    *,
    short_name_to_fqns: dict[str, list[str]],
) -> tuple[str | None, list[str]]:
    """Resolve a package-level re-export target (e.g. ``pkg.Cls`` -> ``pkg.sub.Cls``).

    Returns ``(unique_fqn_or_none, matching_candidates)``.
    """
    if "." not in dotted_target:
        return None, []
    pkg_prefix, short = dotted_target.rsplit(".", 1)
    prefix_dot = f"{pkg_prefix}."
    matches = [
        fqn for fqn in short_name_to_fqns.get(short, ())
        if fqn.startswith(prefix_dot)
    ]
    if len(matches) == 1:
        return matches[0], matches
    return None, matches


def _resolve_relation_ref(
    ref: str,
    *,
    module: str,
    import_map: dict[str, str],
    records_by_fqn: dict[str, ClassRecord],
    short_name_to_fqns: dict[str, list[str]],
) -> str:
    """Resolve a class reference in ``_API_RELATIONS`` to a canonical catalog FQN.

    Resolution order:
    1. Dotted canonical FQN (or ``import_map``-rooted dotted alias) in catalog.
    2. Same-module class (``f"{module}.{ref}"``).
    3. ``import_map[ref]`` (direct FQN or unique re-export inside imported package).
    4. Unique short class name across the discovered catalog.

    Raises ``ValueError`` when unresolved or ambiguous.
    """
    if "." in ref:
        if ref in records_by_fqn:
            return ref
        parts = ref.split(".")
        head = import_map.get(parts[0])
        if head:
            candidate = ".".join([head, *parts[1:]])
            if candidate in records_by_fqn:
                return candidate
            unique, pkg_matches = _resolve_reexport_under_package(
                candidate, short_name_to_fqns=short_name_to_fqns,
            )
            if unique is not None:
                return unique
            if len(pkg_matches) > 1:
                raise ValueError(
                    f"engine_api: ambiguous _API_RELATIONS reference {ref!r} in {module}; "
                    f"candidates: {sorted(pkg_matches)}"
                )
        raise ValueError(
            f"engine_api: unresolved _API_RELATIONS class reference {ref!r} in {module}"
        )

    # 1. Same-module class.
    local_fqn = f"{module}.{ref}"
    if local_fqn in records_by_fqn:
        return local_fqn

    # 2. Module import map (direct match or unique package re-export).
    imported = import_map.get(ref)
    if imported:
        if imported in records_by_fqn:
            return imported
        unique, pkg_matches = _resolve_reexport_under_package(
            imported, short_name_to_fqns=short_name_to_fqns,
        )
        if unique is not None:
            return unique
        if len(pkg_matches) > 1:
            raise ValueError(
                f"engine_api: ambiguous _API_RELATIONS reference {ref!r} in {module}; "
                f"candidates: {sorted(pkg_matches)}"
            )

    # 3. Unique short class name across the discovered catalog.
    matches = short_name_to_fqns.get(ref, [])
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(
            f"engine_api: ambiguous _API_RELATIONS class reference {ref!r} in {module}; "
            f"candidates: {sorted(matches)}"
        )
    raise ValueError(
        f"engine_api: unresolved _API_RELATIONS class reference {ref!r} in {module}"
    )


def _iter_calls_in_order(node: ast.AST) -> list[ast.Call]:
    """Return candidate ``ast.Call`` nodes inside *node* in source pre-order.

    Skips ``<expr>.to_cutter(...)`` receiver chains so solid+cutter parts used
    purely as boolean hole cutters (e.g. ``MetricMachineScrew.from_size(...).to_cutter()``)
    are not mistaken for composed assembly members.
    """
    calls: list[ast.Call] = []

    def _visit(cur: ast.AST) -> None:
        if isinstance(cur, ast.Call):
            if isinstance(cur.func, ast.Attribute) and cur.func.attr == "to_cutter":
                for arg in cur.args:
                    _visit(arg)
                for kw in cur.keywords:
                    _visit(kw.value)
                return
            calls.append(cur)
        for child in ast.iter_child_nodes(cur):
            if isinstance(child, ast.ClassDef):
                continue
            _visit(child)

    _visit(node)
    return calls


def _resolve_expr_to_catalog_fqn(
    expr: ast.expr,
    *,
    module: str,
    import_map: dict[str, str],
    records_by_fqn: dict[str, ClassRecord],
    short_name_to_fqns: dict[str, list[str]],
) -> str | None:
    """Resolve an AST call target expression to a discovered catalog FQN (if any)."""
    if isinstance(expr, ast.Name):
        local_fqn = f"{module}.{expr.id}"
        if local_fqn in records_by_fqn:
            return local_fqn
        imported = import_map.get(expr.id)
        if imported:
            if imported in records_by_fqn:
                return imported
            unique, _ = _resolve_reexport_under_package(
                imported, short_name_to_fqns=short_name_to_fqns,
            )
            if unique is not None:
                return unique
        return None

    parts = _dotted_name(expr)
    if not parts:
        return None
    full = ".".join(parts)
    if full in records_by_fqn:
        return full
    head = import_map.get(parts[0])
    if head:
        candidate = ".".join([head, *parts[1:]])
        if candidate in records_by_fqn:
            return candidate
        unique, _ = _resolve_reexport_under_package(
            candidate, short_name_to_fqns=short_name_to_fqns,
        )
        if unique is not None:
            return unique
    return None


def _resolve_call_member_fqn(
    call: ast.Call,
    *,
    module: str,
    import_map: dict[str, str],
    records_by_fqn: dict[str, ClassRecord],
    short_name_to_fqns: dict[str, list[str]],
) -> str | None:
    """Resolve a direct class instantiation or classmethod factory call to a catalog FQN."""
    direct = _resolve_expr_to_catalog_fqn(
        call.func,
        module=module,
        import_map=import_map,
        records_by_fqn=records_by_fqn,
        short_name_to_fqns=short_name_to_fqns,
    )
    if direct is not None:
        return direct

    if isinstance(call.func, ast.Attribute):
        cls_fqn = _resolve_expr_to_catalog_fqn(
            call.func.value,
            module=module,
            import_map=import_map,
            records_by_fqn=records_by_fqn,
            short_name_to_fqns=short_name_to_fqns,
        )
        if cls_fqn is not None:
            target = records_by_fqn[cls_fqn]
            if any(
                c.kind == "classmethod" and c.name == call.func.attr
                for c in target.constructors
            ):
                return cls_fqn
    return None


def _extract_auto_assembly_members(
    node: ast.ClassDef,
    *,
    own_fqn: str,
    module: str,
    import_map: dict[str, str],
    records_by_fqn: dict[str, ClassRecord],
    short_name_to_fqns: dict[str, list[str]],
) -> list[str]:
    """Pure-AST extraction of composed member FQNs for an assembly class.

    Inspects only the class's own ``__init__``, public ``@classmethod``
    factories (excluding ``demo``), ``_build*``, and ``to_assembly`` methods so
    subclasses do not spuriously inherit base-class member instantiations.
    Filters out self-references, non-geometry data-carrier specs (empty
    ``capabilities``), and pure boolean cutters.
    """
    members: list[str] = []
    seen: set[str] = set()
    for child in node.body:
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        is_public_classmethod = (
            not child.name.startswith("_")
            and child.name != "demo"
            and _has_decorator(child, "classmethod")
        )
        if not (
            child.name == "__init__"
            or is_public_classmethod
            or child.name.startswith("_build")
            or child.name == "to_assembly"
        ):
            continue

        for call in _iter_calls_in_order(child):
            target_fqn = _resolve_call_member_fqn(
                call,
                module=module,
                import_map=import_map,
                records_by_fqn=records_by_fqn,
                short_name_to_fqns=short_name_to_fqns,
            )
            if target_fqn is None or target_fqn == own_fqn or target_fqn in seen:
                continue
            target_rec = records_by_fqn[target_fqn]
            if "solid" not in target_rec.capabilities and "assembly" not in target_rec.capabilities:
                continue
            seen.add(target_fqn)
            members.append(target_fqn)
    return members


def _populate_relations_pass3(
    *,
    records: list[ClassRecord],
    parsed_modules: list[tuple[str, ast.Module, dict[str, str]]],
    record_ast_meta: dict[str, tuple[ast.ClassDef, str, dict[str, str]]],
) -> None:
    """Pass 3 (Schema 1.4): populate ``assembly_members``, ``mating_plane``, and
    auto-inverted / symmetrized ``related_classes`` across all *records*.
    """
    records_by_fqn: dict[str, ClassRecord] = {r.fqn: r for r in records}
    short_name_to_fqns: dict[str, list[str]] = {}
    for rec in records:
        short_name_to_fqns.setdefault(rec.name, []).append(rec.fqn)

    # Parse and index all module-level ``_API_RELATIONS`` declarations.
    declared_by_fqn: dict[str, tuple[dict[str, object], str, dict[str, str]]] = {}
    for module, tree, import_map in parsed_modules:
        raw_relations = _extract_module_api_relations(tree, module=module)
        for cls_name, rel_entry in raw_relations.items():
            owner_fqn = f"{module}.{cls_name}"
            if owner_fqn not in records_by_fqn:
                raise ValueError(
                    f"engine_api: _API_RELATIONS key {cls_name!r} in {module} does not "
                    "match any discovered class in that module"
                )
            declared_by_fqn[owner_fqn] = (rel_entry, module, import_map)

    # Step 1: resolve ``mating_plane`` and ``assembly_members`` for every class.
    for fqn, rec in records_by_fqn.items():
        decl = declared_by_fqn.get(fqn)
        rel_entry = decl[0] if decl is not None else {}
        decl_mod = decl[1] if decl is not None else rec.module
        decl_imp = decl[2] if decl is not None else record_ast_meta[fqn][2]

        if "mating_plane" in rel_entry:
            rec.mating_plane = str(rel_entry["mating_plane"])

        if "assembly_members" in rel_entry:
            raw_members = rel_entry["assembly_members"]
            assert isinstance(raw_members, list)
            if raw_members and "assembly" not in rec.capabilities:
                raise ValueError(
                    f"engine_api: non-empty assembly_members declared for non-assembly "
                    f"class {fqn} (capabilities={rec.capabilities!r})"
                )
            resolved_members: list[str] = []
            seen_members: set[str] = set()
            for ref in raw_members:
                target_fqn = _resolve_relation_ref(
                    ref,
                    module=decl_mod,
                    import_map=decl_imp,
                    records_by_fqn=records_by_fqn,
                    short_name_to_fqns=short_name_to_fqns,
                )
                if target_fqn == fqn:
                    raise ValueError(
                        f"engine_api: _API_RELATIONS[{rec.name!r}]['assembly_members'] "
                        f"in {decl_mod} must not reference itself ({fqn})"
                    )
                target_rec = records_by_fqn[target_fqn]
                if (
                    "solid" not in target_rec.capabilities
                    and "assembly" not in target_rec.capabilities
                ):
                    raise ValueError(
                        f"engine_api: _API_RELATIONS[{rec.name!r}]['assembly_members'] "
                        f"in {decl_mod} cannot reference non-geometry/cutter-only class "
                        f"{target_fqn} (capabilities={target_rec.capabilities!r})"
                    )
                if target_fqn not in seen_members:
                    seen_members.add(target_fqn)
                    resolved_members.append(target_fqn)
            rec.assembly_members = resolved_members
        elif "assembly" in rec.capabilities:
            cls_node, cls_mod, cls_imp = record_ast_meta[fqn]
            rec.assembly_members = _extract_auto_assembly_members(
                cls_node,
                own_fqn=fqn,
                module=cls_mod,
                import_map=cls_imp,
                records_by_fqn=records_by_fqn,
                short_name_to_fqns=short_name_to_fqns,
            )
        else:
            rec.assembly_members = []

    # Step 2: compute auto-inverted assembly edges + symmetric declarative edges.
    related_sets: dict[str, set[str]] = {fqn: set() for fqn in records_by_fqn}

    for asm_fqn, asm_rec in records_by_fqn.items():
        members = asm_rec.assembly_members
        for m_fqn in members:
            related_sets[m_fqn].add(asm_fqn)
            for co_fqn in members:
                if co_fqn != m_fqn:
                    related_sets[m_fqn].add(co_fqn)

    for src_fqn, (rel_entry, decl_mod, decl_imp) in declared_by_fqn.items():
        raw_related = rel_entry.get("related_classes")
        if not raw_related:
            continue
        assert isinstance(raw_related, list)
        for ref in raw_related:
            dst_fqn = _resolve_relation_ref(
                ref,
                module=decl_mod,
                import_map=decl_imp,
                records_by_fqn=records_by_fqn,
                short_name_to_fqns=short_name_to_fqns,
            )
            if dst_fqn != src_fqn:
                related_sets[src_fqn].add(dst_fqn)
                related_sets[dst_fqn].add(src_fqn)

    # Step 3: exclude self and own ``assembly_members``, sort deterministically.
    for fqn, rec in records_by_fqn.items():
        excluded = {fqn} | set(rec.assembly_members)
        rec.related_classes = sorted(related_sets[fqn] - excluded)
