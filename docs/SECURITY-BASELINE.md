# Security baseline

This document defines Carbide's target security contract. It is a design
baseline, not a claim that the controls are already implemented.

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
- Set explicit request-body, prompt, completion, timeout, concurrency, and
  queue limits. Reject malformed JSON and unsupported content types.
- Avoid logging prompts, completions, bearer tokens, API keys, or model
  download credentials by default. Use bounded logs and redact authorization
  headers.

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
Use a separate service identity, port, authentication configuration, writable
state directory, and logs. Studio must be configured as a client of Carbide's
inference API; it must not bypass Carbide's model path and authentication
policy by spawning an unrestricted engine process.

Start with OmniCortex's core/no-PyTorch feature set. Optional retraining,
PyTorch, bitsandbytes, transfer, plugins, remote workers, MCP, and project
execution features require separate dependency, privilege, and network
reviews before they are enabled in the image.

## Secrets and updates

- Inject credentials at runtime from root-owned protected files or an
  approved secret mechanism. Never place them in baked image layers.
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
