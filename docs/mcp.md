# MCP interface — `vibe-cading-engine`

Vibe-cading ships an optional **MCP (Model Context Protocol) server** that exposes
the CAD engine to an LLM client (Claude Code, Claude Desktop, Cursor, or any MCP
client). It lets an agent **introspect** the engine's model classes, read the
**live design context** (tolerance profile + Lego/Technic nominals + doc
pointers), **compile** a model class to STEP/STL/SVG/PNG on your machine, and
**inspect**, **section**, or check **interference** on models, assemblies, or
STEP files — all over a local stdio transport.

This page is the canonical, user-facing reference. The implementation lives under
[`../vibe_cading/mcp/`](../vibe_cading/mcp/); the design rationale is in the
[RFC #41 design plan](design_plans/2026-06-18-mcp-subpackage_design.md).

| | |
|---|---|
| **Server name** | `vibe-cading-engine` |
| **Tool-contract version** | `1.4` |
| **Transport** | MCP **stdio** (JSON-RPC on stdin/stdout) — no network listener, no port, no API key |
| **Trust model** | single-tenant, local-trust (the client and server run on the same machine) |
| **Launch** | `python3 -m vibe_cading.mcp` |
| **Install** | `pip install "vibe-cading[mcp]"` (or `pip install -e ".[mcp]"` from a checkout) |

---

## Install

The `mcp` SDK is an **opt-in extra**. A plain `pip install vibe-cading` (or
`pip install -e .`) does **not** pull it in, so library-only consumers never pay
its dependency weight (the SDK drags `starlette` / `uvicorn` / `pydantic`).

```bash
pip install "vibe-cading[mcp]"   # from PyPI
pip install -e ".[mcp]"          # from a source checkout
```

If you launch the server without the extra installed, it prints one actionable
line and exits non-zero — never a traceback:

```
The MCP interface requires the optional 'mcp' extra.
Install it with:  pip install -e ".[mcp]"
```

> In the default `build123d` Docker container, the system `python3` is the right
> interpreter — run `pip install -e ".[mcp]"` inside the container (or in your
> local Python environment). In a dual-backend VTK environment (`--target cadquery`
> or local `cadquery-ocp`), use `pip install --no-deps -e . && pip install "mcp>=1,<2"`
> so `pip` does not replace `cadquery-ocp` with `cadquery-ocp-novtk`.

---

## Launch

```bash
python3 -m vibe_cading.mcp
```

This serves the eight engine tools over stdio and blocks until the client
disconnects. There is nothing to configure on the server side — no port, no
config file, no credentials.

---

## Connect a client

An MCP client launches the server as a subprocess and speaks JSON-RPC over its
stdio. Point the client's `command` at an interpreter where the `[mcp]` extra is
installed, with the repo importable on `sys.path` (the editable install handles
this). If the client runs from a different working directory, set `cwd` to your
clone.

### Generic MCP client

```json
{
  "mcpServers": {
    "vibe-cading-engine": {
      "command": "python3",
      "args": ["-m", "vibe_cading.mcp"],
      "cwd": "/path/to/vibe-cading"
    }
  }
}
```

### Claude Code

```bash
claude mcp add vibe-cading-engine -- python3 -m vibe_cading.mcp
```

Or commit a project-scoped [`.mcp.json`](https://docs.claude.com/en/docs/claude-code/mcp)
at the repo root with the `mcpServers` block above so collaborators inherit it.

### Claude Desktop

Add the `mcpServers` block above to `claude_desktop_config.json` (macOS:
`~/Library/Application Support/Claude/`, Windows: `%APPDATA%\Claude\`), then
restart the app. Use an absolute interpreter path (e.g. the venv/conda `python`
that has the `[mcp]` extra) plus `cwd` if the engine is not importable from the
default Python.

---

## Tools

The server registers eight tools. Every result is a single JSON object (see
[Response & error envelope](#response--error-envelope)); every result echoes
`tool_contract_version` so a client can detect a surface change.

### 1. `list_engine_classes`

List the engine's model classes from the committed
[`engine_api.json`](design_plans/engine-api-json.md) (deterministic — it reads
the committed contract, it does **not** re-walk the AST).

**Arguments** (all optional):

| Arg | Type | Effect |
|---|---|---|
| `module_prefix` | string | Keep classes whose `fqn` or `module` starts with this prefix (e.g. `vibe_cading.mechanical`). |
| `name_contains` | string | Keep classes whose short name contains this substring (case-insensitive). |

**Result:**

```json
{
  "tool_contract_version": "1.4",
  "engine_api_schema_version": "<from engine_api.json>",
  "count": 2,
  "classes": [
    {
      "fqn": "vibe_cading.mechanical.screws.metric.MetricMachineScrew",
      "name": "MetricMachineScrew",
      "module": "vibe_cading.mechanical.screws.metric",
      "doc_summary": "<first line of the class docstring>"
    }
  ]
}
```

### 2. `query_engine_class`

Return the **full** class record (`fqn`, `name`, `module`, `doc`, `constructors`,
`result_accessor`, Schema `1.2` `capabilities` — the ordered subset of
`["solid", "cutter", "male"]` indicating whether the class exposes `.solid`,
`.to_cutter()`, and/or `.male()` — and Schema `1.3` `design` metadata when
declared, documented in
[`engine-api-json.md`](design_plans/engine-api-json.md)) for one class.

**Arguments:**

| Arg | Type | Effect |
|---|---|---|
| `class_key` | string **(required)** | The class to look up. Matched against `fqn` first; falls back to the short name when the key has no `.` (or when `match="short"`). |
| `match` | `"exact"` \| `"short"` | Default `"exact"`. `"short"` forces short-name matching. |

Lookup is **exact, never fuzzy.** A short name shared by more than one class
returns an `ambiguous_class` error listing the candidate fqns rather than
silently picking one; a miss returns `class_not_found`.

**Result:**

```json
{
  "tool_contract_version": "1.4",
  "engine_api_schema_version": "1.4",
  "class": {
    "fqn": "...",
    "name": "...",
    "doc": "...",
    "constructors": [],
    "result_accessor": ".solid",
    "capabilities": ["solid", "cutter"],
    "design": null,
    "assembly_members": [],
    "related_classes": [],
    "mating_plane": null
  }
}
```

### 3. `get_design_context`

Return a **curated, versioned** aggregate a model author needs to place geometry
on the 8 mm stud grid: the **live tolerance profile**, a **curated allowlist of
real-Lego nominal constants** (read live from
[`vibe_cading/lego/constants.py`](../vibe_cading/lego/constants.py)), and **doc
pointers** (path + anchor — never inlined prose).

**Arguments** (optional):

| Arg | Type | Effect |
|---|---|---|
| `profile` | string | Tolerance-profile name (e.g. `fdm_standard`). Absent ⇒ the resolved default, which honours `.env` `PRINT_PROFILE` / `local/print_profiles_user.json`. An unknown name resolves to `fdm_standard`; the returned `tolerance_profile.name` reflects the *resolved* profile so a typo is visible. |

**Result:**

```json
{
  "tool_contract_version": "1.4",
  "schema_version": "1.2",
  "tolerance_profile": {
    "name": "fdm_standard",
    "process": "fdm",
    "free":  { "radial": 0.0, "axial": 0.0, "slot": 0.0 },
    "slip":  { "radial": 0.0, "axial": 0.0, "slot": 0.0 },
    "press": { "radial": 0.0, "axial": 0.0, "slot": 0.0 }
  },
  "constants": { "STUD_PITCH": 8.0, "BEAM_THICKNESS": 7.8, "...": 0.0 },
  "doc_pointers": [
    { "topic": "Lego Technic dimensions", "path": "docs/lego-technic.md", "anchor": null }
  ]
}
```

> **`tolerance_profile` is host-dependent by design.** On a calibrated host,
> `get_design_context` with no `profile` returns *that host's* profile (e.g.
> `bambu_p1s`), not the shipped `fdm_standard`. Pass `profile` explicitly for a
> reproducible answer. The `constants` block, by contrast, is host-independent
> (real-Lego nominals).

The curated constant set covers the grid/stud, Technic pin-hole, beam, axle,
axle-hole, and Studded-System block nominals. It is an explicit allowlist (not a
reflection sweep) guarded by an anti-drift test, so the payload can never quietly
rot into a lie.

### 4. `compile_model`

Compile a model class or named preset **once on the local machine** and return artifact
**file paths** plus a compact `geometry_summary` (`solids`, `topology_ok`,
`volume_mm3`, `bbox`).

**Arguments:**

| Arg | Type | Effect |
|---|---|---|
| `class_path` | string | Dotted `module.ClassName` of the model to compile (mutually exclusive with `preset`). |
| `preset` | string | Preset ID from `build.toml` / `local/presets.toml` (mutually exclusive with `class_path`). Echoed in result `"preset"`. Missing preset returns `preset_not_found`. |
| `params` | object | Constructor kwargs as a JSON object, e.g. `{"length_in_studs": 5}`. When `preset` is supplied, caller kwargs merge over natively typed TOML preset params (lists, dicts, and strings preserved unmodified). |
| `outputs` | array of `"step"` \| `"stl"` \| `"svg"` \| `"png"` \| `"sheet"` | Formats to produce. Default `["step"]` (or `[preset.format]` when `preset` is supplied). |
| `views` | array of string | View names for `svg`/`png`/`sheet` output (or `["all"]` to expand to all 14 named views). Defaults to `["iso_ne"]` for `svg`/`png`, and `["iso_ne", "iso_sw", "top", "front"]` for `sheet`. |
| `return_inline` | boolean | Opt-in inline SVG text (<= 256 KiB cap) or `ImageContent` attachment for `png`/`sheet` (<= 512 KiB cap). Default `false`. STEP/STL are **never** inlined. |

**Result:**

```json
{
  "tool_contract_version": "1.4",
  "geometry_summary": {
    "solids": 1,
    "topology_ok": true,
    "volume_mm3": 36.12,
    "bbox": { "xmin": -4.0, "xmax": 4.0, "ymin": -4.0, "ymax": 4.0, "zmin": 0.0, "zmax": 5.0, "xspan": 8.0, "yspan": 8.0, "zspan": 5.0 }
  },
  "artifacts": [
    { "format": "step", "path": "/tmp/vibe_cading_mcp_ab12cd/MetricMachineScrew.step" },
    { "format": "svg", "view": "iso_ne", "path": "/tmp/vibe_cading_mcp_ab12cd/MetricMachineScrew_iso_ne.svg" }
  ]
}
```

With `return_inline: true`:
- An `svg` artifact under 256 KiB carries an `"inline"` field with the SVG text (over cap: `"note": "svg exceeded inline cap; path-only"`).
- A `png` or `sheet` artifact under 512 KiB sets `"inline_attached": true` and appends a `types.ImageContent` (`image/png`) block after the JSON `TextContent` in the MCP `CallToolResult` (over cap: `"note": "png exceeded inline cap; path-only"`).

> **Notes.**
> - When `preset` is supplied, the result echoes `"preset": "<id>"` and defaults `outputs` to `[preset.format]`.
> - Artifacts are written under a `vibe_cading_mcp_*` directory in the OS temp
>   root (never the repo tree). Cleanup is left to the OS temp reaper so the
>   returned path is still valid when the client opens it.
> - When `preset` is supplied and sets a top-level `profile = "<name>"` in `local/presets.toml` / `build.toml`, `compile_model` scopes that profile for the build (forwarding into constructors that accept `profile`/`material` and via `track_profile_reads(default_profile=...)` without mutating global `PRINT_PROFILE`). For direct `class_path` calls, the model resolves its own tolerance via `get_profile` / `.env` unless passed in `params`.

### 5. `inspect_model`

Run topological, geometric, feature-catalog, DfAM-FDM printability, and opt-in
B-Rep structural checks on a model class, assembly module, or `.step` file.

**Arguments:**

| Arg | Type | Effect |
|---|---|---|
| `class_path` | string | Dotted `module.ClassName` (or assembly module when `assembly=true`). Mutually exclusive with `step_path`. |
| `step_path` | string | Path to a `.step` / `.stp` file. Mutually exclusive with `class_path`. |
| `params` | object | Optional constructor / `assemble()` kwargs. |
| `assembly` | boolean | When `true`, treat `class_path` as an assembly module exposing `assemble()`. Default `false`. |
| `checks` | array of `"topology"` \| `"summary"` \| `"holes"` \| `"faces"` \| `"dfam"` \| `"structural"` | Checks to run. Default `["topology", "summary", "dfam"]`. Pass `"structural"` to opt into `SC1`–`SC5` verification. |
| `dfam_params` | object | Optional process parameters forwarded to `dfam_check.run_dfam_check` (`nozzle`, `line_width`, `layer_height`, `first_layer_height`, `max_overhang_deg`, `max_bridge_mm`, `rotate_xyz`, `expected_solids`, `spacing`, `strict_grid`). `expected_solids` also drives the standalone `topology` check. |
| `structural_params` | object | Optional parameters forwarded to `structural_check.run_structural_check` (`axis`, `step`, `min_r_over_t`, `min_ligament_factor`, `min_pitch_factor`, `min_boss_wall_ratio`, `line_width`, `sigma_xy`, `sigma_z`, `safety_factor`, `process`, `rotate_xyz`, `force_n`, `moment_nmm`, `torque_nmm`, `load_axes`, `checks` from `sc1`/`sc2`/`sc4`/`sc5`; `sc3` cantilever strain and `sc5` multi-part interlock are Python-library only). Auto-discovers `ManufacturingIntent` from model instances or STEP sidecars/headers when `"structural"` is requested. |

**Result:** echoes `tool_contract_version`, `ok`, `target`, plus each requested
section (`topology`, `summary`, `holes`, `faces`, `dfam`, `structural`). Top-level
`ok` is `false` when any requested `topology`, `dfam`, or `structural` check fails.

### 6. `section_model`

Slice a model class or `.step` file along `X`, `Y`, or `Z` planes, writing
cross-section SVGs and optional edge geometry reports.

**Arguments:**

| Arg | Type | Effect |
|---|---|---|
| `class_path` / `step_path` | string | Exactly one target source (with optional `params` for `class_path`). |
| `axis` | `"X"` \| `"Y"` \| `"Z"` **(required)** | Normal axis of the slice plane(s). |
| `positions` | array of number **(required)** | Non-empty slice coordinates (mm) along `axis`. |
| `include_report` | boolean | Include per-edge circle/line/ellipse measurements. Default `true`. |
| `return_inline` | boolean | Opt-in inline SVG text (<= 256 KiB cap per slice). Default `false`. |

**Result:**

```json
{
  "tool_contract_version": "1.4",
  "axis": "Z",
  "slices": [
    {
      "position": 5.0,
      "svg_path": "/tmp/vibe_cading_mcp_ab12cd/Part_section_Z_5.00.svg",
      "edge_count": 4,
      "report": [
        { "type": "circle", "radius": 2.5, "diameter": 5.0, "centre": [0.0, 0.0] }
      ]
    }
  ]
}
```

With `return_inline: true`, each slice entry includes `"inline"` (or `"note": "svg exceeded inline cap; path-only"`).

### 7. `check_interference`

Compute boolean intersection and residual volumes between two posed parts
(`model_a` and `model_b`) for C6 seated-clearance / removal-path checks and
reference comparisons.

**Arguments:** `model_a` and `model_b` **(both required)**, each an object
with `{class_path | step_path, params?, translate?: [x,y,z], rotate_xyz?: [rx,ry,rz]}`.
When both are given, `rotate_xyz` is applied first (extrinsic X → Y → Z around
`(0, 0, 0)`), then `translate`.

**Result:** `{tool_contract_version, interferes, vol_a_mm3, vol_b_mm3, intersection_volume_mm3, vol_a_minus_b_mm3, vol_b_minus_a_mm3, jaccard}` (`interferes = intersection_volume_mm3 > 1e-6`).

### 8. `list_presets`

List curated public presets (`build.toml`) overlaid by personal presets (`local/presets.toml`,
or `VIBE_PRESETS_PATH`). Pure stdlib — loads zero CAD kernels.

**Arguments** (all optional):

| Arg | Type | Effect |
|---|---|---|
| `tag` | string | Filter by exact tag (case-insensitive). |
| `query` | string | Case-insensitive substring match against `id`, `model`, `description`, `tags`, and `notes`. |
| `source` | `"all"` \| `"public"` \| `"local"` | Default `"all"`. |
| `backend` | `"all"` \| `"cadquery"` \| `"build123d"` | Default `"all"`. |

**Result:**

```json
{
  "tool_contract_version": "1.4",
  "count": 1,
  "presets": [
    { "id": "technic_beam_5stud", "model": "...", "source": "public", "backend": "build123d", "format": "step", "profile": null, "pinned_profile": null }
  ]
}
```

---

## Response & error envelope

Every tool returns an MCP `CallToolResult` whose `content[0]` is a **text
block** holding `json.dumps(payload)`, optionally followed by `ImageContent`
(`image/png`) blocks when `compile_model` produces inline `png`/`sheet`
artifacts. The `isError` flag distinguishes the two shapes:

- **Success** — `isError: false`; `content[0].text` is the tool's result object
  (the shapes shown above).
- **Error** — `isError: true`; `content[0].text` is a structured envelope:

  ```json
  { "error_code": "class_not_found", "message": "No class matching 'Foo'", "detail": "Foo" }
  ```

A Python traceback **never** escapes as a transport crash — every failure, even a
novel OCCT one, is converted to this envelope.

| `error_code` | Raised when |
|---|---|
| `bad_params` | A required argument is missing, mutually exclusive fields conflict, or an argument / `dfam_params` / `structural_params` field / file path has an invalid type or value. |
| `bad_class_path` | A target `class_path` is not a dotted `module.ClassName`. |
| `module_not_found` | Could not import the module named by `class_path`. |
| `class_not_found` | The class / `assemble()` attribute does not exist (also a `query_engine_class` miss). |
| `preset_not_found` | `compile_model` was given a `preset` ID that does not exist in `build.toml` or `local/presets.toml`. |
| `ambiguous_class` | `query_engine_class` short name matches more than one class (`detail` lists the fqns). |
| `model_error` | The model or STEP file raised while resolving its solid (e.g. no `.solid`, non-`Solid` return value, invalid STEP). |
| `bad_view` | `compile_model` got an unknown `svg`/`png`/`sheet` view name. |
| `compile_failed` | CAD backend / OCCT / VTK failed during build, export, render, slicing, or inspection (also the last-resort catch-all). |
| `unknown_tool` | The client called a tool name the server does not register. |

---

## Versioning

The server carries three independent version fields so a client can detect
exactly what changed:

| Field | Versions | Appears on |
|---|---|---|
| `tool_contract_version` (`1.4`) | The **tool surface** — names, argument schemas, result shapes. | Every result. |
| `engine_api_schema_version` | The **class-record schema** that introspection reads. | `list_engine_classes`, `query_engine_class`. |
| `schema_version` (`1.2`) | The **`get_design_context` payload** shape. | `get_design_context`. |

Each follows the same additive-vs-breaking discipline: an **additive** change
(new optional arg with a default, new tool, new result field, new constant in the
allowlist) bumps the **minor**; a **breaking** change (rename/remove a tool or
arg, change a type or tighten optional → required, change a field's meaning) bumps the
**major**. See [`contract.py`](../vibe_cading/mcp/contract.py) for the policy.

---

## Design & licensing notes

- **Deterministic introspection.** `list_engine_classes` / `query_engine_class`
  read the committed `engine_api.json`, kept fresh by CI's `gen_engine_api.py
  --check` gate — they never re-walk the AST, so the same commit always yields
  the same answer.
- **Import isolation.** The `mcp` SDK is confined to two files
  (`__main__.py`, `server.py`); the tool/context/contract modules are SDK-free
  and CAD-backend-free (`cadquery` / `build123d` / `OCP`) at import. CI guards
  ([`check_mcp_import_isolation.py`](../vibe_cading/tools/check_mcp_import_isolation.py)
  and [`check_backend_isolation.py`](../vibe_cading/tools/check_backend_isolation.py))
  enforce this so a plain `import vibe_cading` never drags the SDK or a CAD kernel.
- **Local stdio trust boundary.** The stdio transport uses stdin/stdout only
  (no network listener, single-tenant local trust). Do not add an HTTP, SSE, or
  WebSocket listener without an explicit security/auth design review.

**Further reading:** [requirements](design_plans/2026-06-18-mcp-subpackage_req.md)
· [design](design_plans/2026-06-18-mcp-subpackage_design.md)
· [TL architectural assessment](design_plans/2026-06-17-mcp-subpackage_rfc-tl-assessment.md)
· [`engine_api.json` contract](design_plans/engine-api-json.md)
