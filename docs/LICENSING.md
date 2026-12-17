# Licensing policy and implementation status

**Review date:** 2026-12-17  
**Reviewed default-branch baseline:** `main@22e7b54505882eabc915bf516d6f801cd512cdea`  
**Status:** recommendation and provenance inventory only; no root project license is in force.

## Recommendation

Use **Apache-2.0** for clearly identified, Carbide-owned integration code: the Go gateway and Carbide service adapters in `server/`, image composition in `image/`, original integration scripts/tests, and project-authored documentation. This is a proposed scope, not a license grant. Confirm contributors, copyright ownership, generated-code origins and applicable third-party rights before adding SPDX declarations or publishing a root `LICENSE`.

Do not apply Apache-2.0 to the repository indiscriminately. Carbide deliberately keeps two independently licensed projects as gitlinks:

| Path | Exact pinned source | Treatment |
|---|---|---|
| `platform/mi50-arm` | `HelaFaye/mi50-arm@6810a56500001575faf5e8deee8e5e76aedd1774` | Independent project; follow that repository's license decision and per-component notices. |
| `workbench/omnicortex` | `HelaFaye/OmniCortex@adf932704803756dd7126d66b8dcafc95187be29` | Independent project; its interim rights-reserved status and BSL proposal remain separate. |

The exact gitlink entries are mode `160000`; these are not copied source directories. Do not relicense them through Carbide's root.

## Separate license conditions — do not treat the repository as one licensed work

**Current legal state:** the reviewed repository has no operative root project license. Apache-2.0 is only a proposed future license for rights-cleared, original Carbide-owned material. It is not a present grant and must not be read as covering every path, submodule, image payload, or artifact in the repository.

Carbide and VexRock are separate distributions; `mi50-arm` is the shared platform core; OmniCortex is a separate application. This architecture does not create a common copyright owner or a shared license. A gitlink, build dependency, image inclusion, or API integration does not transfer licensing rights.

| Material | Separate license / condition | What the project must do |
|---|---|---|
| Original Carbide gateway, service adapters, image glue, scripts, tests, and documentation | **Proposed Apache-2.0**, only for files whose authorship and rights are confirmed | Keep this scope narrow. Resolve the Claude-attributed paths and other contributors before issuing a grant. No root grant exists yet. |
| `platform/mi50-arm` and `workbench/omnicortex` gitlinks | **Independent repositories and license scopes** | Follow each pinned repository's own license decision and all notices/conditions. Carbide cannot relicense either submodule. |
| RKNPU kernel-driver patch (PR #6) | **GPL-2.0-derived kernel work** | Preserve the upstream driver license and provenance. Do not label the patch Apache-2.0 merely because it is stored in Carbide. |
| LittleBit CPU/operator POC source | **Carbide-authored candidate; rights still unresolved** | The reviewed source comparison found no substantial copied implementation blocks in the inspected NumPy/Safetensors code, but that is not legal clearance. Keep provenance and authorship review open. |
| LittleBit upstream source and LittleBit checkpoint | **CC BY-NC 4.0**, separately from Carbide | Preserve attribution and license notices; the noncommercial condition remains attached to the material. Do not represent Carbide's proposed Apache grant as permission for commercial use or redistribution of these assets. Record exact checkpoint revision and hashes. |
| Qwen3 base model, tokenizer, datasets, and other model inputs | **Their own model/data terms**; the identified Qwen3 base-model license is Apache-2.0 | Verify each exact artifact and model card independently. A checkpoint's CC BY-NC terms do not erase the base model's separate conditions, and vice versa. |
| Rockchip SDK/runtime and vendor-controlled binaries | **Vendor terms; unresolved where the exact agreement is not recorded** | Do not copy or redistribute until the exact license/agreement and permitted use are verified. |
| Armbian, Proxmox, Debian/Ubuntu packages, firmware, containers, and generated image payloads | **Per-upstream, per-package, or per-artifact terms** | Preserve package copyright/license metadata and generate image-derived SBOMs and notices. The image does not acquire a single Apache license from Carbide. |
| AI-assisted contributions | **Tool terms and copyrightability are a separate rights question, not an open-source license** | Identify the actual service/account terms and human-authored expression. A provider's assignment of whatever rights it has does not clear third-party inputs or automatically establish copyright ownership. |

### Distribution rule

A recipient may rely only on the license applicable to the particular source file or artifact being used. A future Carbide root license can grant rights only in material Carbide is entitled to license. It cannot waive GPL obligations, CC BY-NC conditions, vendor restrictions, third-party package notices, model terms, or the independent terms of either gitlink. For a mixed image, satisfy every included component's applicable conditions and ship the corresponding notices/source where required.

## Path-level scope map

| Current path / source class | Proposed classification | Release condition |
|---|---|---|
| `server/**` | Apache-2.0 candidate for original Carbide code | Verify complete author/contributor chain and any copied snippets before tagging. |
| `image/**` | Apache-2.0 candidate for original image integration | Preserve licenses of Armbian, OS packages, scripts and installed payloads. |
| Carbide-owned `scripts/**`, `tests/**`, root/docs | Apache-2.0 candidate where original | Review file history and generated/vendor content; do not infer ownership from repository location. |
| `platform/mi50-arm`, `workbench/omnicortex` | Independent submodules | Their own inventory and license posture control their contents. |
| PR #6 RKNPU patch | GPL-2.0-derived kernel patch | Keep outside Apache scope; preserve pinned driver provenance. |
| PR #6 extracted production-code regression | Currently declares `SPDX-License-Identifier: GPL-2.0` | Retain upstream-derived test code's applicable terms. |
| PR #7 LittleBit CPU/operator research POC | Independently authored-source candidate; full rights clearance remains required | Pinned-source comparison found no copied implementation blocks in the reviewed NumPy/Safetensors files; retain method/format attribution. The target checkpoint is a separate CC BY-NC 4.0 artifact, with Qwen3 base-model terms also applying. |
| PR #7 actual LittleBit checkpoint | Third-party model artifact | Exclude from Carbide images/releases unless separately licensed for that distribution. |
| Rockchip SDK/runtime material | Vendor-controlled / unresolved | No copying or redistribution absent exact SDK agreement and authorization. |

This is a path-classification map, **not yet a REUSE-compliant or SPDX-complete inventory**. No `.reuse/dep5` or bulk SPDX headers are added while file-level ownership and contribution scope remain unverified.

## Open licensing-sensitive PRs

- **PR #6**, head `f415d08af61239a1355e0ca695ad8e1632ede985`: patch against `lurenJBD/rk3588-rknn-core@a6bcdb120b8a21255c6520f0504a13a5d37b9045`. The upstream driver is GPL-2.0. The patch must preserve that license/provenance. The offline regression test already has a GPL SPDX line.
- **PR #7**, head `42b35500feffa82c6e871cf13e113d62e30148ad`: separate LittleBit operator research POC. The public LittleBit repository is CC BY-NC 4.0. The current NumPy implementation does not import the upstream runtime and no verbatim source copy has been established in this review; keep the POC's authorship/provenance question open and keep the checkpoint separate.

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


## 2026-12-17 contributor-attribution spot-check

GitHub path-history metadata was checked for the proposed project-owned scope. The observations below record Git attribution only; they do not identify a legal copyright owner or establish an assignment.

- `server/tools/configure-omnicortex-links.py` and `server/tools/test_configure_omnicortex_links.py` each have two path-history entries. One is commit `597d3bd597b64654abccd96e3df6dc48b6ea0792`, authored and committed under the GitHub login `claude`, with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. That commit introduced/changed the helper and its test, along with README/docs and the OmniCortex gitlink. These two server paths therefore need explicit authorship/rights review before inclusion in an Apache-2.0 grant.
- The current path-history results for `image/` (37 entries), `scripts/` (97 entries), and `tests/` (97 entries) list the `HelaFaye` author login for all returned entries. The `server/` history returned 32 entries, including the Claude-attributed commit above. The first 100 `docs/` history entries include that same Claude-attributed commit.
- A GitHub account login and a `Co-Authored-By` trailer are not proof of human authorship, copyright ownership, or a valid rights assignment. Confirm the intended human contribution/authorization and applicable tool-output terms for the two server paths. Do not silently remove attribution or assume the project maintainer owns every AI-assisted contribution.

This is a bounded path-history review, not a complete repository-wide contributor ledger or legal clearance. The proposed Apache scope remains limited to paths whose ownership and rights have been confirmed.


## 2026-12-17 AI-assisted output rights — conditional terms review

The contributor spot-check records Claude-attributed Git commits for `server/tools/configure-omnicortex-links.py` and `server/tools/test_configure_omnicortex_links.py`. The GitHub `claude` author login and `Co-Authored-By` trailer are attribution metadata; they do not establish which tool/service was used, the account holder, applicable contractual terms, or authorship of copyrightable expression.

Anthropic's current [Consumer Terms of Service](https://www.anthropic.com/legal/consumer-terms) (effective 2025-10-08) govern individual Claude services, including Claude Code use through individual plans; section 4 assigns the user Anthropic's right, title and interest, if any, in Outputs, subject to compliance with the Terms. Anthropic's [Commercial Terms of Service](https://www.anthropic.com/legal/commercial-terms) (effective 2025-06-17) govern API and other commercial offerings that reference them; section B says Customer owns Outputs and Anthropic assigns its right, title and interest, if any, subject to compliance. The applicable account, service path, agreement version, generation date and any marketplace/provider-specific terms have not been established for the commits in this repository.

A provider-term assignment of rights, if applicable, does not itself establish that an AI-generated passage is copyrightable or clear third-party material. The U.S. Copyright Office's [Part 2 report on AI copyrightability](https://www.copyright.gov/newsnet/2025/1060.html) states that protection depends on sufficient human-authored expressive elements; prompts alone are not enough, while human modification/selection/arrangement may qualify depending on the facts. Preserve the existing path-level review and determine which human-authored contributions, if any, are protectable and controlled by the proposed licensor. Do not treat provider terms or a Git trailer alone as complete rights clearance.


## 2026-12-17 AI output terms — service-path cross-check

The current Anthropic Legal Center lists Consumer Terms effective 2025-10-08 for individual Free/Pro/Max use (including Claude Code through those plans) and Commercial Terms effective 2025-06-17 for Team, Enterprise and API use. Its current Service Specific Terms are effective 2026-08-31; where an offering or agreement links to or references those supplemental terms, they form part of that agreement and control in the event of a conflict for the relevant service. The current Claude Code legal/compliance page also states that direct Anthropic API usage and access through Amazon Bedrock or Google Cloud Agent Platform may be governed by the existing commercial agreement for that route, unless otherwise agreed.

The GitHub `claude` author login and `Co-Authored-By` trailer do not show whether any particular Carbide commit was generated through Claude Free/Pro/Max, Claude Code on an individual plan, Team/Enterprise, an API, a cloud marketplace, another provider, or a different tool entirely. They also do not establish which historical agreement version applied on the output date. Consequently, the rights assignment described in the Consumer Terms or Commercial Terms is **conditional, not established for these commits**. Before relying on it for an Apache-2.0 grant, record the actual service, account/contracting party, provider route, output date, and any applicable supplemental terms, then identify human-authored expressive contributions and third-party input/source obligations.

Official references checked on 2026-12-17: [Anthropic Legal Center](https://www.anthropic.com/legal), [Consumer Terms](https://www.anthropic.com/legal/consumer-terms), [Commercial Terms](https://www.anthropic.com/legal/commercial-terms), [Service Specific Terms](https://www.anthropic.com/legal/service-specific-terms), and [Claude Code legal/compliance](https://code.claude.com/docs/en/legal-and-compliance). The U.S. Copyright Office's [Part 2 report](https://www.copyright.gov/newsnet/2025/1060.html) remains the separate U.S. copyrightability reference: provider terms assigning any rights in output do not alone show that the output contains protectable human authorship or clear third-party material.
