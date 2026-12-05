# Server subtree guidance

Root `AGENTS.md` applies. These additional rules govern `server/`.

- The gateway is a policy boundary, not an inference engine. The GPU backend
  remains a separate process behind a private Unix-domain socket and a second
  API token. Never grant the gateway access to `/dev/kfd`, DRM render nodes,
  model write paths, or engine-admin endpoints. Do not regress the local hop
  to loopback TCP; local TCP would allow other local users to bypass the gateway.
- Keep the initial gateway dependency-free (Go standard library) unless a
  dependency has a clear security/maintenance case and a pinned version.
- Preserve the loopback-only default, caller-token authentication, independent
  backend-token authentication, TLS requirement for non-loopback binds,
  private Unix-socket backend, strict route/method allowlist,
  request-body and concurrency limits, and streaming/SSE behaviour.
- Do not forward caller credentials, cookies, API keys, client-IP/original-URL
  headers, or caller-supplied forwarded-identity headers to the inference
  engine. Replace caller auth with the independent engine credential. Do not log prompts,
  completions, tokens, or authorization headers.
- Any new API route or method expands the attack surface. Add a specific test,
  validate the matching engine API contract, and update the security review.
- Keep gateway, engine and Studio as separate unprivileged identities in the
  default standalone profile. The gateway receives only `carbide-api` socket
  access; only the engine belongs to `carbide-models` and receives device
  access for its selected backend; Studio receives neither. The optional
  Proxmox worker profile omits Studio and the full workbench. Use
  sysusers.d/tmpfiles.d provisioning and systemd credentials for secrets,
  not argv or environment-variable values.
- Keep AMD KFD/DRM, Mali DRM/compute and Rockchip NPU device interfaces
  separate. Resolve the actual device node and driver relationship on the host;
  do not give the gateway devices or treat a generic render node as the NPU.
- Run `go test -race ./...`, `go vet ./...`, and an ARM64 Linux cross-build
  before changing the gateway. Physical runtime, systemd sandbox, TLS exposure,
  and per-accelerator tests remain separate evidence levels.
