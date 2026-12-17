# Inference engine review

Updated: 2026-12-02

## Current candidate

The best-known gfx906-oriented candidate from the OmniCortex hardware guide is
[mxxm-t/mx-llama.cpp](https://github.com/mxxm-t/mx-llama.cpp), currently
`master` at:

```text
557a6068f4c5c8fb0ba9982d2a912eeeb2dcaa08
```

The comparison point inspected was upstream
[ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) at:

```text
ee4671584cbb7da8a281e7ee846c61083fb63f58
```

Both histories diverge from common commit
`aaa807c568f2ffdb50d51455658ee91f5cbeedc1`. The fork has 217 commits after
that base; upstream has 449. This is substantial divergence, not a small
gfx906-only patch. The MX repository is MIT-licensed, is a fork of upstream,
and its root `AGENTS.md` says it is not a target for drive-by changes. Carbide
will consume it read-only unless its maintainers explicitly permit changes.

**Status: candidate only, not yet accepted as the production engine.** Do not
float `master` in image builds. A release requires a reviewed immutable SHA,
build provenance, GPU parity, model correctness, and runtime/security tests.

## What was checked

At the exact MX head above:

- The README and OmniCortex `docs/MX_LLAMA.md` describe gfx906-specific
  repacked weights, HIP build support, and multi-GPU/tensor-parallel additions.
- Its HIP CMake file exposes `AMDGPU_TARGETS` and has a ROCm minimum of 6.3.
  OmniCortex's documented single-gfx906 build uses
  `-DGGML_HIP=ON -DAMDGPU_TARGETS=gfx906 -DGGML_HIP_GRAPHS=ON
  -DGGML_HIP_RCCL=OFF`. The mi50-arm platform guide builds ROCm 6.3.3 from
  source for ARM64. This is a build recipe, not proof that this exact source
  compiles or runs on the physical MI50/RK3588.
- `tools/server/server-http.cpp` recognises `--host` values ending in
  `.sock`, switches the listener to `AF_UNIX`, and binds a Unix-domain socket.
  Its bundled `vendor/cpp-httplib/httplib.cpp` contains the corresponding
  `sockaddr_un`/AF_UNIX implementation. Thus the Carbide engine template's
  `/run/carbide/engine.sock` transport is supported by this source revision.
- `common/arg.cpp` provides `--api-key-file` (one key per line),
  `--no-ui`, `--no-ui-mcp-proxy`, `--offline`, `--split-mode`, and
  `--load-mode dio`. The latter is the load mode documented for the
  non-coherent RK3588 workflow in OmniCortex's MX guide.
- The MX server's experimental `/cors-proxy` uses
  `LLAMA_SERVER_DEBUG_PROXY_ALLOW_PRIVATE` as a test-only escape hatch:
  any non-empty value permits private target addresses. Current upstream
  instead passes an explicit `allow_private_urls` parameter. Carbide's
  engine template therefore disables the UI/MCP proxy and unsets that
  environment variable; the gateway also has no route for `/cors-proxy`.
- The MX HTTP server, authentication, and CORS middleware files differ from
  upstream in several places. A spot comparison of server HTTP/auth and the
  security unit-test file showed identical content in the examined areas, but
  that is not a full code audit of the fork's other 217 commits.

## Carbide boundary

The current integration uses two independent credentials:

1. A client-facing bearer token checked by `carbide-gateway`.
2. A separately provisioned engine API key loaded by the gateway and by
   `llama-server --api-key-file`.

The gateway proxies only the supported OpenAI inference routes to
`/run/carbide/engine.sock`. It replaces client authentication with the engine
credential, and strips cookies, API keys, forwarded identity, client-IP, and
original-URL headers. The socket is intended to be owned by
`carbide-engine:carbide-api`, mode `0770`, with the gateway process in
`carbide-api`. This keeps the engine HTTP server off TCP and prevents direct
unauthenticated local access.

The candidate engine unit uses:

- `--host /run/carbide/engine.sock`;
- `--api-key-file=%d/engine-api-token`;
- `--no-ui --no-ui-mcp-proxy --offline`;
- `--split-mode none --load-mode dio`;
- `HSA_USERPTR_FOR_PAGED_MEM=0`;
- `GGML_ENABLE_CUSTOM_AR=0` initially, until the multi-GPU peer-write path
  is separately qualified (the first target is one MI50).

The gateway receives no GPU devices. The engine service receives only the
required DRM/KFD device nodes through its systemd device policy. The systemd
files are integration templates and must be verified on the target image.

## Required acceptance work

Before making the MX revision the release engine:

1. Complete a focused review of the fork-only changes from the common base,
   especially server routing/auth, filesystem/model handling, HTTP/WebSocket
   lifecycle, custom kernels, HIP memory management, and any assembly or
   peer-to-peer paths.
2. Build the exact pinned revision on the supported ARM64 ROCm 6.3.3 toolchain.
   Retain compiler output, CMake cache, build IDs, and binary SHA-256.
3. Test the actual `llama-server` executable with the systemd credential file,
   Unix socket mode/ownership, model-load path, shutdown/restart, and gateway
   API. Verify that the engine has no TCP listeners.
4. Run gfx906 `test-backend-ops` with a hard fail if no GPU is visible; verify
   HIP reports the real MI50 and compare deterministic CPU/HIP outputs.
5. Run model-load and inference smoke tests with exact GGUF and tokenizer
   hashes. Include long-context allocation and KV-cache memory headroom tests.
6. Run a sustained inference/thermal test on the physical MI50/RK3588, inspect
   kernel logs for DMA/coherency/IB/ring faults, and repeat cold boots.
7. Review API authentication, socket permissions, model/cache permissions,
   request limits, streaming aborts, denial-of-service behaviour, log
   redaction, and service isolation against the built binary.
8. Compare the MX candidate with current upstream plus any required minimal
   gfx906 patches. Select the engine based on correctness, security review,
   supportability and measured model performance—not fork preference alone.

## Not yet verified

No ARM64 MX build, ROCm HIP execution, real MI50 model inference, GPU parity,
socket/systemd integration against the actual engine, throughput, long-context
stability, physical thermal soak, or complete server security audit has been
performed by Carbide. The CPU-only OmniCortex integration results and Carbide
gateway tests do not establish any of these.
