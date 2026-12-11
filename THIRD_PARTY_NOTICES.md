# Third-Party Notices

ContinuityLab is distributed under the MIT License (see [LICENSE](LICENSE)).
This file records the license and provenance position of every component that
ships with, or is required to build and run, the project. Dependencies are
installed from public package indexes at install time; they are **not vendored**
into the distributed artifacts, except where noted below.

Scope of this review (2026-12-10): direct and transitive Python dependencies,
dashboard build toolchain, reused or adapted source code, external algorithms
and research references, fonts/icons/textures/artwork, audio and game assets,
code snippets taken from external documentation, and bundled/generated release
artifacts. No component with unknown or incompatible licensing is included.

## 1. Python runtime dependencies (installed via pip; not vendored)

| Package | Version | License (SPDX) | Source |
|---|---|---|---|
| annotated-doc | 0.0.7 | MIT | https://github.com/fastapi/annotated-doc |
| annotated-types | 0.8.0 | MIT | https://github.com/annotated-types/annotated-types |
| anyio | 4.16.0 | MIT | https://github.com/agronholm/anyio |
| certifi | 2026.11.20 | MPL-2.0 | https://github.com/certifi/python-certifi |
| click | 8.5.1 | BSD-3-Clause | https://github.com/pallets/click/ |
| fastapi | 0.166.0 | MIT | https://github.com/fastapi/fastapi |
| greenlet | 3.5.6 | MIT AND PSF-2.0 | https://github.com/python-greenlet/greenlet |
| h11 | 0.16.0 | MIT | — |
| httpcore | 1.0.9 | BSD-3-Clause | https://github.com/encode/httpcore |
| httpx | 0.29.0 | BSD-3-Clause | https://github.com/encode/httpx/blob/master/CHANGELOG.md |
| idna | 3.21 | BSD-3-Clause | https://github.com/kjd/idna/blob/master/HISTORY.md |
| markdown-it-py | 4.3.0 | MIT License | https://github.com/executablebooks/markdown-it-py |
| mdurl | 0.1.2 | MIT License | https://github.com/executablebooks/mdurl |
| opentelemetry-api | 1.46.1 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pydantic | 2.14.4 | MIT | https://github.com/pydantic/pydantic |
| pydantic-core | 2.50.5 | MIT | https://github.com/sponsors/samuelcolvin |
| pygments | 2.21.0 | BSD-2-Clause | https://github.com/pygments/pygments |
| rich | 15.0.0 | MIT | https://github.com/Textualize/rich |
| starlette | 1.10.0 | BSD-3-Clause | https://github.com/Kludex/starlette |
| typing-extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions/issues |
| typing-inspection | 0.4.5 | MIT | https://github.com/pydantic/typing-inspection |
| uvicorn | 0.56.0 | BSD-3-Clause | https://github.com/Kludex/uvicorn/releases |
| websockets | 17.4 | BSD-3-Clause | https://github.com/python-websockets/websockets |

All runtime dependencies are permissively licensed (MIT, BSD-2/3-Clause,
Apache-2.0, PSF-2.0 or MPL-2.0). None imposes redistribution restrictions on
ContinuityLab's own code.

## 2. Python development and test extras (not distributed)

| Package | Version | License (SPDX) | Source |
|---|---|---|---|
| iniconfig | 2.3.1 | MIT | https://github.com/pytest-dev/iniconfig |
| playwright | 1.65.3 | Apache-2.0 | https://github.com/Microsoft/playwright-python |
| pluggy | 1.7.0 | MIT | https://github.com/pytest-dev/pluggy |
| pytest | 9.2.0 | MIT | https://github.com/pytest-dev/pytest |
| pytest-asyncio | 1.5.0 | Apache-2.0 | https://github.com/pytest-dev/pytest-asyncio/issues |
| pytest-timeout | 2.4.0 | MIT | — |

## 3. Dashboard build toolchain (npm; build-time only, not redistributed)

The React dashboard is built with the npm toolchain below and the **compiled
output** (`dashboard/dist`) is bundled into the wheel and sdist as a
ContinuityLab-owned MIT-licensed build artifact. The toolchain packages
themselves are not redistributed. Licenses across the locked toolchain
(`dashboard/package-lock.json`):

**Apache-2.0** (2 packages): `baseline-browser-mapping`, `typescript`.

**BSD-3-Clause** (2 packages): `d3-ease`, `source-map-js`.

**CC-BY-4.0** (1 packages): `caniuse-lite`.

**ISC** (13 packages): `d3-color`, `d3-dispatch`, `d3-drag`, `d3-interpolate`, `d3-selection`, `d3-timer`, `d3-transition`, `d3-zoom`, `electron-to-chromium`, `lru-cache`, `picocolors`, `semver`, `yallist`.

**MIT** (117 packages): `@babel/code-frame`, `@babel/compat-data`, `@babel/core`, `@babel/generator`, `@babel/helper-compilation-targets`, `@babel/helper-globals`, `@babel/helper-module-imports`, `@babel/helper-module-transforms`, `@babel/helper-plugin-utils`, `@babel/helper-string-parser`, `@babel/helper-validator-identifier`, `@babel/helper-validator-option`, `@babel/helpers`, `@babel/parser`, `@babel/plugin-transform-react-jsx-self`, `@babel/plugin-transform-react-jsx-source`, `@babel/template`, `@babel/traverse`, `@babel/types`, `@esbuild/aix-ppc64`, `@esbuild/android-arm`, `@esbuild/android-arm64`, `@esbuild/android-x64`, `@esbuild/darwin-arm64`, `@esbuild/darwin-x64`, `@esbuild/freebsd-arm64`, `@esbuild/freebsd-x64`, `@esbuild/linux-arm`, `@esbuild/linux-arm64`, `@esbuild/linux-ia32`, `@esbuild/linux-loong64`, `@esbuild/linux-mips64el`, `@esbuild/linux-ppc64`, `@esbuild/linux-riscv64`, `@esbuild/linux-s390x`, `@esbuild/linux-x64`, `@esbuild/netbsd-x64`, `@esbuild/openbsd-x64`, `@esbuild/sunos-x64`, `@esbuild/win32-arm64`, `@esbuild/win32-ia32`, `@esbuild/win32-x64`, `@jridgewell/gen-mapping`, `@jridgewell/remapping`, `@jridgewell/resolve-uri`, `@jridgewell/sourcemap-codec`, `@jridgewell/trace-mapping`, `@rolldown/pluginutils`, `@rollup/rollup-android-arm-eabi`, `@rollup/rollup-android-arm64`, `@rollup/rollup-android-x64`, `@rollup/rollup-darwin-arm64`, `@rollup/rollup-darwin-x64`, `@rollup/rollup-freebsd-arm64`, `@rollup/rollup-freebsd-x64`, `@rollup/rollup-linux-arm-gnueabihf`, `@rollup/rollup-linux-arm-musleabihf`, `@rollup/rollup-linux-arm64-gnu`, `@rollup/rollup-linux-arm64-musl`, `@rollup/rollup-linux-loong64-gnu`, `@rollup/rollup-linux-loong64-musl`, `@rollup/rollup-linux-ppc64-gnu`, `@rollup/rollup-linux-ppc64-musl`, `@rollup/rollup-linux-riscv64-gnu`, `@rollup/rollup-linux-riscv64-musl`, `@rollup/rollup-linux-s390x-gnu`, `@rollup/rollup-linux-x64-gnu`, `@rollup/rollup-linux-x64-musl`, `@rollup/rollup-openbsd-x64`, `@rollup/rollup-openharmony-arm64`, `@rollup/rollup-win32-arm64-msvc`, `@rollup/rollup-win32-ia32-msvc`, `@rollup/rollup-win32-x64-gnu`, `@rollup/rollup-win32-x64-msvc`, `@types/babel__core`, `@types/babel__generator`, `@types/babel__template`, `@types/babel__traverse`, `@types/d3-color`, `@types/d3-drag`, `@types/d3-interpolate`, `@types/d3-selection`, `@types/d3-transition`, `@types/d3-zoom`, `@types/estree`, `@types/prop-types`, `@types/react`, `@types/react-dom`, `@vitejs/plugin-react`, `@xyflow/react`, `@xyflow/system`, `browserslist`, `classcat`, `convert-source-map`, `csstype`, `debug`, `esbuild`, `escalade`, `fsevents`, `gensync`, `js-tokens`, `jsesc`, `json5`, `loose-envify`, `ms`, `nanoid`, `node-releases`, `postcss`, `react`, `react-dom`, `react-refresh`, `rollup`, `scheduler`, `update-browserslist-db`, `use-sync-external-store`, `vite`, `zustand`.

Notable attributions:

- **React / React DOM** (MIT, Copyright (c) Meta Platforms, Inc. and its
  affiliates and its contributors): https://github.com/facebook/react
- **React Flow (`@xyflow/react`)** (MIT, Copyright (c) 2019-2025 webkid
  GmbH): https://reactflow.dev/ — renders the quest dependency graph view
  (capability 6, `dashboard/src/views/QuestGraph.tsx`, lazy-loaded). Per the
  MIT license the on-screen attribution link in the graph corner is kept
  visible (`proOptions={{ hideAttribution: false }}`; no Pro subscription).
  Added in Phase 2 (v0.2.0-alpha) together with its transitive runtime
  dependencies: `@xyflow/system`, `zustand`, `use-sync-external-store`,
  `classcat` (MIT) and the d3 modules `d3-color`, `d3-dispatch`, `d3-drag`,
  `d3-ease` (BSD-3-Clause), `d3-interpolate`, `d3-selection`, `d3-timer`,
  `d3-transition`, `d3-zoom` (ISC), plus the `@types/d3-*` type packages
  (MIT). All are permissively licensed; none is vendored.
- **Vite, Rollup, esbuild, PostCSS, Babel** (MIT): build-time bundlers only.
- **TypeScript** (Apache-2.0, Microsoft): https://github.com/microsoft/TypeScript
- **caniuse-lite** (CC-BY-4.0, browserslist project): browser-compatibility
  data consumed at build time by autoprefixer/browserslist. Attribution:
  "Based on caniuse data (CC-BY-4.0), https://github.com/browserslist/caniuse-lite".
  The derived vendor-prefix decisions embedded in compiled CSS are not a
  redistribution of the dataset.
- **certifi** (MPL-2.0): file-level copyleft applies to certifi's own files;
  certifi is installed as an httpx dependency and not vendored. License text:
  https://www.mozilla.org/en-US/MPL/2.0/
- **packaging** (Apache-2.0 OR BSD-2-Clause), **greenlet** (MIT AND PSF-2.0),
  **typing-extensions** (PSF-2.0): dual/compound licenses satisfied by the
  permissive options.

## 4. Reused or adapted source code

None. No third-party source files are copied, vendored or adapted into this
repository. The minimisation algorithm is an **independent reimplementation**
of the published ddmin algorithm (research reference, not code reuse); see
[ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md).

## 5. Fonts, icons, textures, artwork, audio

None are bundled. The dashboard uses a system font stack only
(`dashboard/src/styles.css`); the demonstration game renders with Godot's
built-in Control nodes and has no image, texture or audio assets
(`game/` contains only `.gd`, `.tscn`, `.godot` and `.md` files). The Godot
engine itself (MIT) is an external runtime requirement, not redistributed.

## 6. Code snippets from external documentation

None taken verbatim. Protocol and API designs are original; published
algorithmic concepts are cited as research references in
[ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md) and surveyed in
[docs/PRIOR_ART.md](docs/PRIOR_ART.md).

## 7. Bundled and generated release artifacts

- `dashboard/dist/*` — compiled dashboard, ContinuityLab-owned MIT build
  artifact produced from the sources in `dashboard/src`.
- `dist/continuitylab-0.1.0-py3-none-any.whl`, `dist/continuitylab-0.1.0.tar.gz`
  — generated release artifacts containing only ContinuityLab-owned files plus
  the bundled dashboard build.
- `examples/demo-project/` — ContinuityLab-authored example project.

## 8. External tools (not redistributed)

| Tool | License | Role |
|---|---|---|
| Python 3.11+ | PSF-2.0 | runtime |
| Node.js | MIT | dashboard build |
| uv | Apache-2.0 OR MIT | environment and build tooling |
| hatchling | MIT | Python build backend |
| Godot Engine 4.7.x | MIT | demonstration game runtime and adapter host |
| Playwright | Apache-2.0 | optional browser acceptance tests |

License texts for all packages above are available from their public source
repositories or package indexes. Where a license requires preservation of
copyright notices (MIT, BSD, Apache-2.0, CC-BY-4.0), the notices above identify
the rights holders; no ContinuityLab claim of ownership over third-party work
is made or implied.
