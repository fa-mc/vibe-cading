# Live 3D Viewer — Standalone Browser Server

`vibe_cading/tools/view.py` pushes a model class (or assembly) to the
**standalone OCP CAD Viewer** (`python3 -m ocp_vscode`) for live 3D inspection
in a browser tab or an agent session's internal browser. No IDE is required.
(When an agent session renders interactive 3D objects directly, that is an
acceptable alternative.)

For the static SVG-based validation workflow (`preview.py`, `section_slicer.py`),
see the *Asset Validation* section of [`vibe/references/step-and-validation.md`](../vibe/references/step-and-validation.md).
Those run headless with no viewer server needed; this page is about the
interactive viewer.

---

## The client/server split (read this first)

`view.py` is only a **client**. It tessellates geometry and pushes it over a
websocket to a viewer server that must *already be listening* (default port
**3939**). It never starts a viewer itself.

---

## Standalone browser viewing

### 1. Start the server

```bash
python3 -m ocp_vscode --host 0.0.0.0 --port 3939
```

It runs in the foreground and prints its URL. Use a second terminal for
`view.py`, or background it.

> **Use `--host 0.0.0.0`, not the default `127.0.0.1`.** The default binds to
> loopback only, which a container port mapping (`docker/compose.yaml` or
> `docker run -p`) cannot reach from outside the container.

### 2. Open the viewer tab

<http://localhost:3939/viewer>

`/` redirects to `/viewer`. Open this URL in a browser tab (or in an agent
session's internal browser) and **leave this tab open** — see the gotchas below.

### 3. Push a model

```bash
python3 vibe_cading/tools/view.py vibe_cading.mechanical.gears.spur.SpurGear \
    --params module=1.0 teeth=20 face_width=5.0
```

The model appears in the browser tab. `--demo` and `--assembly` work identically.
Models expose a backend-neutral [`vibe_cading.geometry.Solid`](../vibe_cading/geometry/solid.py)
via `.solid` (or `list[AssemblyPiece]` of `(Solid, name, color)` tuples for
`--demo` and `--assembly`); `view.py` unwraps each `Solid` via `.to_ocp()` for
`ocp_vscode` without importing `cadquery`.

---

## Container networking and LAN access

[`docker/compose.yaml`](../docker/compose.yaml) publishes port 3939 directly
(`0.0.0.0:3939:3939`):

```bash
docker compose -f docker/compose.yaml up -d --build
docker compose -f docker/compose.yaml exec dev bash
```

Run the server and `view.py` in the **same** container — `view.py` connects to
`ws://127.0.0.1` and `OCP_PORT` overrides only the port, not the host, so a
split setup is awkward to wire up. Run `exec` twice (or background the server)
in the same container.

Inside that container, start the server (`python3 -m ocp_vscode --host 0.0.0.0
--port 3939`) and push with `view.py` as usual. The viewer is reachable at
`http://localhost:3939/viewer` locally and at `http://<host-lan-ip>:3939/viewer`
from a phone, tablet, or second machine on your LAN.

> `--host 0.0.0.0` on the server **and** the published port (`3939:3939`) on the
> container are both required. Either one alone leaves the viewer unreachable
> from outside. There is no authentication in front of the viewer, so do not
> expose it on a network you do not trust.

---

## Gotchas

**The browser tab must be open *before* you push.** The server does not buffer
models for a client that is not connected yet. If no browser is registered it
drops the payload and logs:

```
No browser registered. Please open the viewer in a browser or refresh the viewer page
```

Meanwhile `view.py` still reports `Showing <Class>` and exits 0 — it confirms
the *server* accepted the model, and cannot see whether a browser was attached.
**If a push seems to vanish, open or refresh the viewer tab and re-run.**

**Only one viewer per port.** The standalone server refuses to start if the port
is taken (`Port 3939 is already in use.`, exit 1). Stop the existing process, or
run the second on another port and point the client at it with `OCP_PORT`:

```bash
python3 -m ocp_vscode --host 0.0.0.0 --port 3940
OCP_PORT=3940 python3 vibe_cading/tools/view.py <module.path.ClassName>
```

**No viewer at all** → `view.py` aborts with exit 1 and a message telling you
how to start one. It deliberately does *not* proceed silently; before this guard
existed it printed `Showing <Class>` and exited 0 having transmitted nothing.
This holds for a dead `OCP_PORT` too: the port is probed, not just resolved.

**`--export` is exempt (and preserves multi-body compounds).** The STEP file is
written before the viewer is needed, so with no viewer (or even without
`ocp_vscode` installed) the export still succeeds and exits 0 — it only warns on
stderr that nothing was displayed. For multi-model views, `--demo`, and
`--assembly`, `--export` writes all pieces as a multi-body STEP compound via
`Solid.compound(...)` (never a boolean union), preserving individual solid
counts. Headless export therefore stays usable in scripts and `&&` chains (e.g.
the calibration-gauge step in [print-tolerances.md](print-tolerances.md)).

---

## Reference

`python3 -m ocp_vscode --help` lists every option — camera/control mode, theme,
grid, axes, tessellation tolerances, default colors. To persist preferences,
`python3 -m ocp_vscode --create_configfile` writes `~/.ocpvscode_standalone`.

Model class files must never import `ocp_vscode` or carry a `__main__` viewer
block — `vibe_cading/tools/view.py` is the only sanctioned consumer, and this is
CI-enforced. See the *OCP Viewer — Dedicated Entry Point* section of
[`vibe/references/viewer-and-demos.md`](../vibe/references/viewer-and-demos.md).
