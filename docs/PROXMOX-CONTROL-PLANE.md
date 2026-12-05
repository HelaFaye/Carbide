# Proxmox control-plane integration

## Boundary

The Proxmox integration is a management-plane adapter, not part of the
OpenAI-compatible inference gateway. It runs in the Carbide management
environment: either a separate unprivileged management guest on the same
physical PVE host or another machine. It does not need to run in the PVE host
OS or in GPU worker guests.

The first implementation is deliberately read-only. It can query the PVE API
version, nodes, QEMU guests, LXC guests and node storage. It cannot create,
clone, configure, start, stop, migrate or delete guests; change storage; run
commands; or access arbitrary files. This lets Carbide verify connectivity,
authentication, inventory shape and least-privilege API permissions before
adding lifecycle operations.

## Credentials and transport

- Use a dedicated, revocable PVE API token identity; never use root@pam or
  a PVE password for unattended integration.
- Store only the token secret in a root-owned mode-0600 credential file and
  provide the token ID separately as non-secret configuration.
- The client rejects symlinked, non-regular, group/world-accessible or weak
  token files. It never accepts a token in a URL or command-line argument.
- Require HTTPS. Verify the PVE certificate against system trust or an
  explicitly configured CA bundle. There is no insecure TLS mode.
- Disable redirects so an Authorization header cannot be forwarded to a
  redirect target. Apply request timeouts and a bounded response size.
- The API client issues GET requests only. No arbitrary path or HTTP method
  is exposed to callers.
- Keep PVE API credentials out of Studio session tokens, worker credentials,
  the inference gateway and engine API. Do not log the token or request
  Authorization header.

The exact ACL privilege set is not hard-coded here: it must be established
against the selected PVE release and the exact inventory endpoints, then
recorded in the deployment profile. Grant only the audit privileges needed
for node, guest and storage inventory, with privilege separation enabled.

## Current implementation

The server/proxmox package is a standard-library-only Go package, separate
from server/gateway. Its API is currently limited to:

- Version
- Nodes
- Guests(node, "qemu"|"lxc")
- Storage(node)

The client validates the HTTPS origin, token ID and protected secret file,
supports an optional CA bundle, rejects redirects and non-JSON/oversized
responses, and validates node identifiers before constructing endpoint paths.
Tests use a local TLS test server and a test CA; no live PVE endpoint or
credential is used in CI.

## Next gates before lifecycle management

1. Validate the read-only calls and exact ACLs against a disposable PVE 9.x
   environment; capture sanitized response fixtures and API schema/version.
2. Add a typed inventory/capability model that distinguishes node, guest,
   device assignment and runtime capabilities. Do not infer accelerator
     access from guest metadata alone.
3. Define immutable worker profiles for CPU, MI50 and RK3588 NPU workers,
   including exact guest type, host-owned driver assumptions, device mapping,
   model access, gateway/engine socket placement and restart policy.
4. Add lifecycle methods only for fixed, owner-authorized operations with
   typed inputs and policy validation. Do not add arbitrary API proxying,
   shell, file, console, or unrestricted config endpoints.
5. Add idempotency, task polling, cancellation, audit events, rate limits and
   failure/reconciliation tests before enabling guest creation or mutation.
6. Keep the management adapter's credentials and service identity separate
   from inference gateway, engine and worker credentials.

A successful unit test proves the client contract against fixtures. It does
not prove PVE ACL sufficiency, guest provisioning, accelerator passthrough,
worker correctness or physical hardware qualification.


## Inventory command

The one-shot server/cmd/carbide-proxmox-inventory command runs in the external
management environment and writes a JSON snapshot of PVE version, nodes,
QEMU guests, LXC guests and storage. It refuses to run as root. A token ID is
passed as non-secret configuration; the token secret is read only from a
protected file or systemd CREDENTIALS_DIRECTORY. The command reports offline
or partially unavailable nodes in the JSON and returns status 2 for a partial
snapshot. It has no guest lifecycle operations and does not install anything
on the PVE host.
