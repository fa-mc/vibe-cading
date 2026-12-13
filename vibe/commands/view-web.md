---
description: Serve the standalone OCP CAD viewer in a browser and push a model to it
argument-hint: <module.path.ClassName> [--params key=value ...]  OR  --assembly <module.path>
---

View a model in the **standalone browser viewer**. Full guide:
[`docs/viewer.md`](../../docs/viewer.md).

`vibe_cading/tools/view.py` is only a client — it needs a viewer already
listening on port 3939. The `ocp_vscode` package ships a standalone server that
runs with no IDE required. (If your agent session can render interactive 3D
objects directly, you may use that instead.) Three steps, in this order:

**1. Is a viewer already up?** If `curl -s -o /dev/null -w '%{http_code}'
http://localhost:3939/viewer` returns `200`, skip to step 3 — only one process
may hold the port.

**2. Start the server** (background it; it runs in the foreground otherwise):

```
python3 -m ocp_vscode --host 0.0.0.0 --port 3939
```

Use `--host 0.0.0.0`, not the default `127.0.0.1` — loopback is unreachable
from outside a container. Port 3939 is published in `docker/compose.yaml`. Then
open <http://localhost:3939/viewer> (or open it in the session browser) and
**leave the tab open**.

**3. Push the model:**

```
python3 vibe_cading/tools/view.py $ARGUMENTS
```

## Interpreting the result

- **`No OCP CAD Viewer is listening`, exit 1** — step 2 was skipped or the
  server died. Start it and re-run.
- **`Showing <Class>`, exit 0, but the user sees nothing** — the *server* got
  the model but no browser was registered to receive it. The server log says
  `No browser registered`. Ask the user to open or refresh
  <http://localhost:3939/viewer>, then push again. The model is not buffered,
  so it must be re-sent after the tab connects.
- **`Port 3939 is already in use`** — another viewer instance already holds it.
  Either use that one, or serve on another port and point the client at it
  with `OCP_PORT=<port>`.

Never add `ocp_vscode` imports or `if __name__ == "__main__":` viewer blocks to
model class files to work around a viewer problem — that is CI-enforced, and
`vibe_cading/tools/view.py` is the only sanctioned entry point. For multi-part
assemblies the target module must expose a top-level `assemble()` returning
`(solid, name, color)` tuples and the user must pass `--assembly`; propose the
assembly module and wait for approval before creating one.
