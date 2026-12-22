# LICENSE FAQ

`vibe-cading` is licensed under the **[Apache License, Version 2.0](LICENSE)** (`Apache-2.0`). This page is a plain-language guide to common questions; it is **not legal advice**. The binding terms are in [LICENSE](LICENSE) (together with [NOTICE](NOTICE)). For your specific situation, consult a lawyer.

---

## Why Apache-2.0?

`vibe-cading` is designed to be an open, durable Python CAD library and engineering-skills toolkit that makers, creators, AI agents, and commercial products can build on without copyleft friction:

- **Safe for both open-source and proprietary designs.** Creators can import `vibe-cading` primitives, cutters, and `ToleranceProfile` utilities into open-source or closed-source parametric models, desktop apps, and hosted services without copyleft source-disclosure requirements on their own code.
- **Explicit patent grant and retaliation (§3).** Contributors grant a clear patent license covering their contributions, with automatic patent-license termination if a recipient initiates patent litigation alleging infringement by the project.
- **Trademark protection (§6) & attribution ([NOTICE](NOTICE), §4).** Downstream redistributions must preserve `LICENSE`, [NOTICE](NOTICE), and copyright/attribution notices, note modified files, and may not use the `vibe-cading` name or trademarks to imply endorsement without permission.
- **Built-in inbound = outbound contributions (§5).** Contributions submitted via pull request are automatically licensed under Apache-2.0 with no separate Contributor License Agreement (CLA) required.
- **Ecosystem alignment.** Matches [CadQuery](https://github.com/CadQuery/cadquery) and [build123d](https://github.com/gumyr/build123d) (both Apache-2.0). *(Note: OpenCASCADE / OCCT, an upstream runtime dependency of those backends, is licensed under LGPL-2.1 with the OCCT exception.)*

---

## Common scenarios ("am I allowed to…?")

| Scenario | Allowed under Apache-2.0? |
|---|---|
| Design a part with `vibe-cading` and sell the printed physical parts. | ✅ Yes. Output is yours; no restriction on commercial manufacturing or sales. |
| Share or sell generated STEP / STL / 3MF / GLB files. | ✅ Yes. Generated geometry output is yours. |
| Import `vibe-cading` into a closed-source / proprietary parametric design or commercial application. | ✅ Yes. No copyleft requirement to open your own design or application source. |
| Embed `vibe-cading` inside a hosted web app or cloud service. | ✅ Yes. No network copyleft disclosure obligation. |
| Fork `vibe-cading` and redistribute modified versions of the library. | ✅ Yes — include a copy of [LICENSE](LICENSE) and [NOTICE](NOTICE), preserve existing notices, and mark any files you modified (§4). |
| Market a competing product under the `vibe-cading` brand or trademark. | ❌ No. Section 6 explicitly excludes trademark rights beyond factual origin/NOTICE attribution. |

---

## Contributions & file headers

- **No CLA required.** Pull requests are covered directly by Apache-2.0 Section 5 (*Submission of Contributions*): you retain copyright on your work and grant the project and users an Apache-2.0 license to your contribution.
- **SPDX file header.** Every new non-empty `.py` file under `vibe_cading/` (including `vibe_cading/tools/`) and `examples/` must include `# SPDX-License-Identifier: Apache-2.0` near the top of the file (CI-enforced via `vibe_cading/tools/check_license_headers.py`; see [CONTRIBUTING.md §1](CONTRIBUTING.md#-1-license)).

---

## Historical releases

Releases up to and including **`v0.6.1`** (and their historical git commits) were originally published under `AGPL-3.0-or-later`. Starting from **`v0.7.0`** onward, `vibe-cading` is licensed under **`Apache-2.0`**.

---

## Where to ask follow-up questions

- **Legal interpretation for your project:** consult a lawyer; maintainers cannot provide legal advice.
- **Apache-2.0 in general:** see the [Apache License 2.0 FAQ](https://www.apache.org/foundation/license-faq.html).
- **Contribution questions:** open a [GitHub Discussion](https://github.com/fa-mc/vibe-cading/discussions) or an issue tagged `discussion`.
