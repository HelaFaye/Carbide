# Licensing policy and implementation status

**Review date:** 2026-12-17  
**Reviewed default-branch baseline:** `main@3f93bb8324844a07e52ca53d98831fc3820e14c2`  
**Status:** recommendation and provenance inventory only; no root project license is in force.

## Recommendation

Use **Apache-2.0** for clearly identified, Carbide-owned integration code: the Go gateway and Carbide service adapters in `server/`, image composition in `image/`, original integration scripts/tests, and project-authored documentation. This is a proposed scope, not a license grant. Confirm contributors, copyright ownership, generated-code origins and applicable third-party rights before adding SPDX declarations or publishing a root `LICENSE`.

Do not apply Apache-2.0 to the repository indiscriminately. Carbide deliberately keeps two independently licensed projects as gitlinks:

| Path | Exact pinned source | Treatment |
|---|---|---|
| `platform/mi50-arm` | `HelaFaye/mi50-arm@0ca0c2bcd4054783ab8e07be4af704ac2198861f` | Independent project; follow that repository's license decision and per-component notices. |
| `workbench/omnicortex` | `HelaFaye/OmniCortex@adf932704803756dd7126d66b8dcafc95187be29` | Independent project; its interim rights-reserved status and BSL proposal remain separate. |

The exact gitlink entries are mode `160000`; these are not copied source directories. Do not relicense them through Carbide's root.

## Path-level scope map

| Current path / source class | Proposed classification | Release condition |
|---|---|---|
| `server/**` | Apache-2.0 candidate for original Carbide code | Verify complete author/contributor chain and any copied snippets before tagging. |
| `image/**` | Apache-2.0 candidate for original image integration | Preserve licenses of Armbian, OS packages, scripts and installed payloads. |
| Carbide-owned `scripts/**`, `tests/**`, root/docs | Apache-2.0 candidate where original | Review file history and generated/vendor content; do not infer ownership from repository location. |
| `platform/mi50-arm`, `workbench/omnicortex` | Independent submodules | Their own inventory and license posture control their contents. |
| PR #13 RKNPU patch | GPL-2.0-derived kernel patch | Keep outside Apache scope; preserve pinned driver provenance. |
| PR #13 extracted production-code regression | Currently declares `SPDX-License-Identifier: GPL-2.0` | Retain upstream-derived test code's applicable terms. |
| PR #12 LittleBit CPU/operator research POC | Independently authored-source candidate; full rights clearance remains required | Pinned-source comparison found no copied implementation blocks in the reviewed NumPy/Safetensors files; retain method/format attribution. The target checkpoint is a separate CC BY-NC 4.0 artifact, with Qwen3 base-model terms also applying. |
| PR #12 actual LittleBit checkpoint | Third-party model artifact | Exclude from Carbide images/releases unless separately licensed for that distribution. |
| Rockchip SDK/runtime material | Vendor-controlled / unresolved | No copying or redistribution absent exact SDK agreement and authorization. |

This is a path-classification map, **not yet a REUSE-compliant or SPDX-complete inventory**. No `.reuse/dep5` or bulk SPDX headers are added while file-level ownership and contribution scope remain unverified.

## Open licensing-sensitive PRs

- **PR #13**, head `676b53d015f5b2cc862f181d145b5ed95a5c5fee`: patch against `lurenJBD/rk3588-rknn-core@a6bcdb120b8a21255c6520f0504a13a5d37b9045`. The upstream driver is GPL-2.0. The patch must preserve that license/provenance. The offline regression test already has a GPL SPDX line.
- **PR #12**, head `feec17ad8bc54290108eeb610e48c4268986123e`: separate LittleBit operator research POC. The public LittleBit repository is CC BY-NC 4.0. The current NumPy implementation does not import the upstream runtime and no verbatim source copy has been established in this review; the maintainer identifies the original local POC implementation as authored by Alisha Faye; retain separate attribution for the upstream method/format and keep the checkpoint separate.

Neither PR is merged into the reviewed `main` baseline above. Recheck their exact heads before merging or including their files in any distribution.

## Required implementation sequence

1. Complete contributor and rights-holder review for Carbide-owned files.
2. Maintain the source inventory in [THIRD_PARTY_INVENTORY.md](THIRD_PARTY_INVENTORY.md), adding exact pins, affected paths, modifications and artifact destinations.
3. Review the Proxmox source-build inventory separately; the many upstream PVE packages retain their own licenses.
4. Generate SPDX identifiers and `.reuse/dep5` only for files with verified license expressions and cleared rights.
5. Add the full Apache-2.0 text and root `LICENSE` only after the intended project scope is approved.
6. Generate release-specific SBOMs and notice bundles from actual image/rootfs artifacts, including firmware and package licenses.

Do not represent CI source tests, a successful build, or a linked submodule as evidence of license clearance.

This document is a technical provenance record, not legal advice. Obtain qualified legal review for uncertain derivative-work boundaries and redistribution restrictions.


## 2026-12-17 maintainer authorship declaration

The maintainer, HelaFaye (Alisha Faye), declares authorship of original Carbide-specific project work except where an identifiable third-party contributor, upstream source, copied material, or adapted material is recorded separately in this inventory. Repository-level authorship does not override file-level notices or third-party license obligations.

This declaration leaves the separate license boundaries above intact: the RKNPU kernel patch and extracted production-code regression remain GPL-2.0; LittleBit source and checkpoint material retain their separate CC BY-NC 4.0 terms; Qwen3 base-model terms, Rockchip SDK/runtime conditions, and the independent MI50 and OmniCortex submodules remain separate.

No root project license or bulk SPDX declarations are added by this declaration. The proposed Apache-2.0 scope remains limited to original Carbide-owned work and excludes all material governed by independent third-party or submodule licenses.
