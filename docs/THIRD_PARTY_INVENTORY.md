# Third-party source and license inventory

**Review date:** 2026-12-17  
**Carbide baseline:** `main@9043749dd13d5e804a6d5bbeadf9f54cee7fb039`  
**Purpose:** source provenance and license tracking; not a release SBOM or a complete notice bundle.

## Integrated submodules

| Component | Repository / exact revision | License posture | Carbide handling |
|---|---|---|---|
| MI50 platform core | [HelaFaye/mi50-arm](https://github.com/HelaFaye/mi50-arm/tree/6810a56500001575faf5e8deee8e5e76aedd1774) `6810a56500001575faf5e8deee8e5e76aedd1774` | No root license at reviewed revision; component patches include GPL, NCSA, MIT and other upstream obligations | Keep the gitlink independent. See the submodule `CREDITS.md` and `docs/PATCH-PROVENANCE.md`. |
| OmniCortex workbench | [HelaFaye/OmniCortex](https://github.com/HelaFaye/OmniCortex/tree/adf932704803756dd7126d66b8dcafc95187be29) `adf932704803756dd7126d66b8dcafc95187be29` | Interim rights-reserved posture; BSL 1.1 draft is not operative | Keep the gitlink independent; do not imply Apache coverage or a BSL grant. |

## Kernel and NPU candidate sources

| Source | Exact pin | License | Affected Carbide work |
|---|---|---|---|
| Linux kernel | Linux kernel source selected by the relevant pinned Armbian framework/kernel revision; PR-specific validation pin must be recorded | GPL-2.0-only default, with per-file exceptions | Kernel-derived patches and UAPI usage must be classified by the actual target files. |
| Armbian build framework | PR #6 validation used `armbian/build@db15c9ea657a9723dfb62d0c862d17a33987d12a` | GPL-2.0 | Build-time input; not relicensed by Carbide. |
| `lurenJBD/rk3588-rknn-core` | `a6bcdb120b8a21255c6520f0504a13a5d37b9045` | GPL-2.0 | PR #6 MEM_SYNC patch modifies driver code; preserve GPL provenance. |
| Rockchip RKNN SDK/runtime | Exact SDK build/header/library authorization not established for PR #7 | Vendor terms; public headers include express-permission/confidentiality notices in the reviewed integration context | Keep SDK headers, libraries and binaries external until exact authorization and redistribution scope are verified. |

The Linux kernel's default is GPL-2.0-only; the syscall exception is limited to qualifying UAPI headers and does not convert kernel driver patches into permissively licensed code. See the [kernel license rules](https://www.kernel.org/doc/html/latest/process/license-rules.html).

## Research models and methods

| Source | Revision / terms | Affected work | Distribution rule |
|---|---|---|---|
| [SamsungLabs/LittleBit](https://github.com/SamsungLabs/LittleBit) | Pinned in the OmniCortex integration at `8d119d30b64c25f8750f82cceeb7bd0044221b78`; upstream source declares CC BY-NC 4.0 | OmniCortex external training/evaluation path; Carbide PR #7 studies representation behavior | No commercial reuse of covered upstream material; checkpoint has separate base-model and artifact terms. |
| LittleBit Qwen3 checkpoint | `LittleBitLLM/littlebit-qwen3-8b-0.55bpw`; exact model revision/hash not yet recorded in Carbide | PR #7 operator POC | User-supplied artifact only; exclude from image and release unless separately cleared. |
| H-Neurons | [thunlp/H-Neurons](https://github.com/thunlp/H-Neurons), MIT | OmniCortex research lineage | Applies to upstream-covered code, not all related methods or the full workbench. |
| NeuronScope | [RudrenduPaul/NeuronScope](https://github.com/RudrenduPaul/NeuronScope), MIT | OmniCortex interventions lineage | Source comparison and file-level attribution remain in OmniCortex's coverage audit. |
| ComfyUI | External application; GPL-3.0 | Optional OmniCortex integration | Preserve its own license; custom-node boundary is unresolved in OmniCortex. |

The LittleBit checkpoint's exact model card, base-model terms, dataset and tokenizer terms must be recorded independently from the source repository's CC BY-NC 4.0 license.

## Proxmox source-built profile

Carbide's optional Proxmox VE dashboard/host workstream builds a collection of upstream Proxmox, Debian and UI projects from pinned source maps under `docs/PROXMOX-SOURCES.md` and `config/proxmox-source-repository-map.json`. This inventory does not reproduce their full license matrix. Each source package, vendored dependency, generated binary and linked UI asset must retain its upstream license and required notices. Do not apply Carbide's proposed Apache-2.0 to that upstream source set.

## Build and shipped inputs requiring artifact-level review

- Armbian framework, kernel, U-Boot, Device Tree and patch series.
- Ubuntu/Debian base packages and AMD graphics firmware; firmware files can have individual redistribution terms.
- ROCm components and their nested third-party libraries; ROCm is component-licensed, not covered by one blanket grant.
- llama.cpp or mx-llama.cpp and their vendor/submodule build dependencies.
- Python/Go build dependencies, browser assets and Android/desktop packages.
- User-supplied model weights, tokenizers, datasets and conversion outputs.

A source checkout list is not proof that every item is included in an image. Conversely, a build-time dependency may introduce license/notice obligations even if its source is not committed here.

## Release readiness

No complete image-rootfs SBOM, generated-license report or binary notice bundle was produced by this review. Do not treat this source register as sufficient release notices. Generate those from the exact built artifact and retain the source revision, package version, license expression, file notice and SHA-256 for each included component.
