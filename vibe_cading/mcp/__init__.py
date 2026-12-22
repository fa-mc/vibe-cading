# SPDX-License-Identifier: Apache-2.0

"""``vibe_cading.mcp`` — the engine's optional MCP (stdio) interface.

This subpackage exposes eight deterministic engine tools
(``list_engine_classes``, ``query_engine_class``, ``get_design_context``,
``compile_model``, ``inspect_model``, ``section_model``,
``check_interference``, ``list_presets``) over the Model Context Protocol on
**stdio**, runnable as::

    python -m vibe_cading.mcp

It is a *thin adapter* over already-validated, already-CI-fresh seams
(``vibe_cading.tools.model_loader``, ``vibe_cading.tools.preview``, the
committed ``engine_api.json``, and ``vibe_cading.print_settings``); it adds no
domain logic and no re-derivation of param-parsing, ``sys.path`` handling, or
solid resolution.

Isolation invariant (enforced by
``vibe_cading/tools/check_mcp_import_isolation.py``)
---------------------------------------------------------------------------
This module is a **package marker only**.  It MUST NOT import ``server``,
``tools``, ``context``, or the ``mcp`` SDK.  Importing the package name
therefore stays both ``mcp``-SDK-free and CAD-kernel-free, preserving the property
that a plain ``import vibe_cading`` never drags the optional ``mcp`` dependency
or its ASGI stack onto a library-only consumer.  Only ``__main__.py`` and
``server.py`` may import the ``mcp`` SDK; ``tools.py`` / ``context.py`` /
``contract.py`` stay SDK-free (their unit tests import them with ``mcp`` absent,
which is what enforces that discipline).
"""
