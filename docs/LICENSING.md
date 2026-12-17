# Licensing policy and implementation status

**Review date:** 2026-12-17  
**Reviewed default-branch baseline:** `main@c487c599084f5d6ea5a1798397ac8a10a0a435d7`  
**Status:** recommendation and provenance inventory only; no root project license is in force.

## Recommendation

Use **Apache-2.0** for clearly identified, Carbide-owned integration code: the Go gateway and Carbide service adapters in `server/`, image composition in `image/`, original integration scripts/tests, and project-authored documentation. This is a proposed scope, not a license grant. Confirm contributors, copyright ownership, generated-code origins and applicable third-party rights before adding SPDX declarations or publishing a root `LICENSE`.

Do not apply Apache-2.0 to the repository indiscriminately. Carbide deliberately keeps two independently licensed projects as gitlinks:

| Path | Exact pinned source | Treatment |
|---|---|---|
| `platform/mi50-arm` | `HelaFaye/mi50-arm@b4a122a29fa3470851bae490e8fb3762e5550896` | Independent project; follow that repository's license decision and per-component notices. |
| `workbench/omnicortex` | `HelaFaye/OmniCortex@adf932704803756dd7126d66b8dcafc95187be29` | Independent project; its interim rights-reserved status and BSL proposal remain separate. |

The exact gitlink entries are mode `160000`; these are not copied source directories. Do not relicense them through Carbide's root.

## Separate license conditions — do not treat the repository as one licensed work

**Current legal state:** the reviewed repository has no operative root project license. Apache-2.0 is only a proposed future license for rights-cleared, original Carbide-owned material. It is not a present grant and must not be read as covering every path, submodule, image payload, or artifact in the repository.

Carbide and VexRock are separate distributions; `mi50-arm` is the shared platform core; OmniCortex is a separate application. This architecture does not create a common copyright owner or a shared license. A gitlink, build dependency, image inclusion, or API integration does not transfer licensing rights.

| Material | Separate license / condition | What the project must do |
|---|---|---|
| Original Carbide gateway, service adapters, image glue, scripts, tests, and documentation | **Proposed Apache-2.0**, only for files whose authorship and rights are confirmed | Keep this scope narrow. Confirm the maintainer-authored scope and separately identify upstream, third-party, copied or adapted material before issuing a grant. No root grant exists yet. |
| `platform/mi50-arm` and `workbench/omnicortex` gitlinks | **Independent repositories and license scopes** | Follow each pinned repository's own license decision and all notices/conditions. Carbide cannot relicense either submodule. |
| RKNPU kernel-driver patch (PR #13) | **GPL-2.0-derived kernel work** | Preserve the upstream driver license and provenance. Do not label the patch Apache-2.0 merely because it is stored in Carbide. |
| LittleBit CPU/operator POC source | **Carbide-authored candidate; rights still unresolved** | The reviewed source comparison found no substantial copied implementation blocks in the inspected NumPy/Safetensors code, but that is not legal clearance. Keep provenance and authorship review open. |
| LittleBit upstream source and LittleBit checkpoint | **CC BY-NC 4.0**, separately from Carbide | Preserve attribution and license notices; the noncommercial condition remains attached to the material. Do not represent Carbide's proposed Apache grant as permission for commercial use or redistribution of these assets. Record exact checkpoint revision and hashes. |
| Qwen3 base model, tokenizer, datasets, and other model inputs | **Their own model/data terms**; the identified Qwen3 base-model license is Apache-2.0 | Verify each exact artifact and model card independently. A checkpoint's CC BY-NC terms do not erase the base model's separate conditions, and vice versa. |
| Rockchip SDK/runtime and vendor-controlled binaries | **Vendor terms; unresolved where the exact agreement is not recorded** | Do not copy or redistribute until the exact license/agreement and permitted use are verified. |
| Armbian, Proxmox, Debian/Ubuntu packages, firmware, containers, and generated image payloads | **Per-upstream, per-package, or per-artifact terms** | Preserve package copyright/license metadata and generate image-derived SBOMs and notices. The image does not acquire a single Apache license from Carbide. |
| Maintainer authorship | Original Carbide-specific work is declared by Alisha Faye, subject to separately identified upstream, third-party, copied or adapted material. | This declaration does not expand the proposed Apache-2.0 scope or override component-specific terms. |

### Distribution rule

A recipient may rely only on the license applicable to the particular source file or artifact being used. A future Carbide root license can grant rights only in material Carbide is entitled to license. It cannot waive GPL obligations, CC BY-NC conditions, vendor restrictions, third-party package notices, model terms, or the independent terms of either gitlink. For a mixed image, satisfy every included component's applicable conditions and ship the corresponding notices/source where required.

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
- **PR #12**, head `feec17ad8bc54290108eeb610e48c4268986123e`: separate LittleBit operator research POC. The public LittleBit repository is CC BY-NC 4.0. The current NumPy implementation does not import the upstream runtime and no verbatim source copy has been established in this review; the maintainer identifies the original local POC implementation as authored by Alisha Faye; retain separate attribution for upstream method/format and keep the checkpoint separate.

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

The maintainer, Alisha Faye (HelaFaye), declares authorship of original Carbide-specific project work except where an identifiable third-party contributor, upstream source, copied material or adapted material is recorded separately in this inventory. Repository-level authorship does not override file-level notices or third-party license obligations.

This declaration leaves the separate license boundaries above intact: RKNPU kernel changes and extracted production-code regression tests remain GPL-2.0; LittleBit source and checkpoint material retain their separate CC BY-NC 4.0 terms; Qwen3 base-model terms, Rockchip SDK/runtime conditions, and the independent MI50 and OmniCortex submodules remain separate.

No root project license or bulk SPDX declarations are added by this declaration. The proposed Apache-2.0 scope remains limited to original Carbide-owned work and excludes material governed by independent third-party or submodule licenses.
