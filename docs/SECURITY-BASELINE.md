# Security baseline

This document defines Carbide's security contract. The initial gateway
implementation in `server/gateway/` enforces several front-door controls,
but the complete system is not yet qualified.

## Inference API

- Bind to `127.0.0.1` by default. Do not listen on `0.0.0.0` or a LAN address
  unless the operator explicitly configures remote access.
- A non-loopback listener requires a cryptographically random bearer token
  with at least 256 bits of entropy and TLS. A deployment behind a trusted
  VPN or TLS-terminating proxy must state that boundary explicitly and must
  not leave an unauthenticated cleartext listener reachable outside it.
- Keep inference and administrative surfaces separate. The OpenAI-compatible
  inference API must not expose shell execution, arbitrary file reads/writes,
  package management, model repository code execution, MCP administration, or
  image-build operations.
- The gateway currently sets request-body and in-flight limits and rejects
  malformed JSON and unsupported content encodings/content types. Prompt,
  completion-token, queue and engine-specific timeout limits still need to be
  enforced against the pinned backend contract.
- Avoid logging prompts, completions, bearer tokens, API keys, or model
  download credentials by default. Use bounded logs and redact authorization
  headers.

### Gateway controls currently implemented

The gateway defaults to loopback, requires a client bearer token on its
inference routes, and requires TLS for non-loopback listeners. It proxies only
to a private Unix-domain socket, validates a second engine API key, replaces
the client token with the engine token, applies a route/method allowlist,
bounds JSON bodies and concurrency, strips caller credentials and sensitive
forwarded headers, removes backend CORS/cookie headers, and preserves SSE
delivery. The gateway is non-root and has no GPU device access. The engine is
a separate non-root service with narrowly granted DRM/KFD access. Studio is
also a separate non-root process with no GPU access, its own token and a
loopback-only listener. The `carbide-api` group grants only socket access;
`carbide-models` grants model reads only to the engine.

Gateway CI run 47020892546 passes race tests, `go vet`, and the static ARM64
cross-build. These checks do not verify the actual MX engine, its model path,
socket permissions on the target, image ownership, remote TLS deployment,
ROCm/HIP, or physical hardware. Those remain acceptance requirements.

## Model and artifact handling

- Keep the model directory under a configured root. Resolve paths before use;
  reject traversal, unexpected symlinks, devices, sockets, and non-regular
  files.
- Pin Hugging Face repository revisions and tokenizer/config revisions.
  Record downloaded-file SHA-256 values. Do not execute custom model Python
  code by default.
- Treat GGUF and other weight files as untrusted inputs. Validate format,
  size, tensor metadata, quantization, and the selected engine's supported
  model types before loading.
- Keep model caches separate from source, credentials, and runtime sockets.
  The inference service should not write into its source checkout.

## Process and OS boundary

- Run the inference process as a dedicated unprivileged user.
- Use a dedicated systemd unit with explicit read/write paths and only the
  capabilities and address families required. Preserve access to the actual
  GPU device nodes; do not enable `PrivateDevices=yes` without proving the
  required DRM/KFD device access remains available.
- Restrict writable paths to state/cache/log directories. Make source and
  configuration read-only to the service.
- Grant access only to the required `/dev/kfd` and `/dev/dri/renderD*`
  nodes, using udev/group policy and exact device ACLs. Do not grant broad
  access to all block devices or all of `/dev`.
- Keep kernel/bootloader/firmware updates outside the inference daemon's
  privileges.

## Workbench boundary

OmniCortex Studio and its job/management features are a separate service.
Use the `carbide-studio` identity, port 7870, independent Studio token,
private state/runtime directories, and logs. Studio does not join `carbide-api`
or `carbide-models`; its linked-host client uses the client-facing gateway
token to communicate with `127.0.0.1:7869`. Studio must be configured as a client of Carbide's
inference API; it must not bypass Carbide's model path and authentication
policy by spawning an unrestricted engine process.

Start with OmniCortex's core/no-PyTorch feature set. Optional retraining,
PyTorch, bitsandbytes, transfer, plugins, remote workers, MCP, and project
execution features require separate dependency, privilege, and network
reviews before they are enabled in the image.

## Secrets and updates

- Inject the client, engine, and Studio credentials at runtime from root-owned
  protected files or an approved secret mechanism. Never place them in baked
  image layers. systemd `LoadCredential=` provides each service only its
  required credential.
- Do not put API keys in shell arguments, systemd unit text, reports, manifests,
  benchmark files, or CI logs.
- Updates must be signed or hash-verified, staged, and reversible. Keep the
  previous bootable image and known-good configuration available.
- Health checks must not reveal secrets or internal filesystem paths.

## Qualification

Tests must cover loopback-only defaults, authentication failures, TLS policy,
request limits, path traversal and symlink rejection, service-user permissions,
logging redaction, restart behaviour, and device access. Hardware-specific
GPU availability is a separate gate. Until implemented and tested, the above
items are requirements, not achieved properties.
