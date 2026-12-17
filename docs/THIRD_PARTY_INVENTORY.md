# Third-party source and license inventory

**Review date:** 2026-12-17  
**Carbide baseline:** `main@3f93bb8324844a07e52ca53d98831fc3820e14c2`  
**Purpose:** source provenance and license tracking; not a release SBOM or a complete notice bundle.

## Integrated submodules

| Component | Repository / exact revision | License posture | Carbide handling |
|---|---|---|---|
| MI50 platform core | [HelaFaye/mi50-arm](https://github.com/HelaFaye/mi50-arm/tree/0ca0c2bcd4054783ab8e07be4af704ac2198861f) `0ca0c2bcd4054783ab8e07be4af704ac2198861f` | No root license at reviewed revision; component patches include GPL, NCSA, MIT and other upstream obligations | Keep the gitlink independent. See the submodule `CREDITS.md` and `docs/PATCH-PROVENANCE.md`. |
| OmniCortex workbench | [HelaFaye/OmniCortex](https://github.com/HelaFaye/OmniCortex/tree/adf932704803756dd7126d66b8dcafc95187be29) `adf932704803756dd7126d66b8dcafc95187be29` | Interim rights-reserved posture; BSL 1.1 draft is not operative | Keep the gitlink independent; do not imply Apache coverage or a BSL grant. |

## Kernel and NPU candidate sources

| Source | Exact pin | License | Affected Carbide work |
|---|---|---|---|
| Linux kernel | Linux kernel source selected by the relevant pinned Armbian framework/kernel revision; PR-specific validation pin must be recorded | GPL-2.0-only default, with per-file exceptions | Kernel-derived patches and UAPI usage must be classified by the actual target files. |
| Armbian build framework | PR #13 validation used `armbian/build@db15c9ea657a9723dfb62d0c862d17a33987d12a` | GPL-2.0 | Build-time input; not relicensed by Carbide. |
| `lurenJBD/rk3588-rknn-core` | `a6bcdb120b8a21255c6520f0504a13a5d37b9045`; root `LICENSE` blob `d159169d1050894d3ea3b98e1c965c4058208fe1`; `src/include/rknpu_gem.h` blob `a5a7f02dce35154bbab67a0b6651a85c9b5451c5` | GPL-2.0; header declares `SPDX-License-Identifier: GPL-2.0` | PR #13 patch modifies this exact header's validator; preserve GPL-2.0 provenance. |
| Rockchip RKNN SDK/runtime | Exact SDK build/header/library authorization not established for PR #12 | Vendor terms; public headers include express-permission/confidentiality notices in the reviewed integration context | Keep SDK headers, libraries and binaries external until exact authorization and redistribution scope are verified. |

The Linux kernel's default is GPL-2.0-only; the syscall exception is limited to qualifying UAPI headers and does not convert kernel driver patches into permissively licensed code. See the [kernel license rules](https://www.kernel.org/doc/html/latest/process/license-rules.html).

## Research models and methods

| Source | Revision / terms | Affected work | Distribution rule |
|---|---|---|---|
| [SamsungLabs/LittleBit](https://github.com/SamsungLabs/LittleBit) | Pinned in the OmniCortex integration at `8d119d30b64c25f8750f82cceeb7bd0044221b78`; upstream source declares CC BY-NC 4.0 | OmniCortex external training/evaluation path; Carbide PR #12 studies representation behavior | No commercial reuse of covered upstream material; checkpoint has separate base-model and artifact terms. |
| LittleBit Qwen3 checkpoint | `LittleBitLLM/littlebit-qwen3-8b-0.55bpw`; exact model revision/hash not yet recorded in Carbide | PR #12 operator POC | User-supplied artifact only; exclude from image and release unless separately cleared. |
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


## 2026-12-17 verification addendum — RKNPU and LittleBit source comparison

### RKNPU MEM_SYNC patch (Carbide PR #13)

The exact driver source pin is `lurenJBD/rk3588-rknn-core@a6bcdb120b8a21255c6520f0504a13a5d37b9045`. Its root `LICENSE` is GNU GPL version 2 (blob `d159169d1050894d3ea3b98e1c965c4058208fe1`). The patched file `src/include/rknpu_gem.h` (blob `a5a7f02dce35154bbab67a0b6651a85c9b5451c5`) contains `SPDX-License-Identifier: GPL-2.0` and identifies Rockchip copyright with a modification attribution to lurenJBD. Carbide's `patches/rknpu/0001-memsync-allow-empty-in-range.patch` changes only the empty-size rejection in that helper. Keep the patch and any extracted production-code test under the applicable GPL-2.0 provenance; do not classify them as Apache-2.0.

### LittleBit source and model are separate material

The official implementation source reviewed is [`SamsungLabs/LittleBit@8d119d30b64c25f8750f82cceeb7bd0044221b78`](https://github.com/SamsungLabs/LittleBit/tree/8d119d30b64c25f8750f82cceeb7bd0044221b78), whose `LICENSE` blob `c657cab45c850057a63b3605897f5195f3c4ac02` is CC BY-NC 4.0. The relevant upstream files are `quantization/modules/littlebit.py` (blob `7fd854e576475f90cf40590d7ee3b95e74a16271`) and `quantization/utils/binary_packer.py` (blob `5602b33cf45a6ff6a4e4f153b0079db85465d62`).

Compared with those exact files:
- Carbide PR #12's `scripts/research/littlebit_rknpu/littlebit_linear.py` and `extract_layer.py` use NumPy/Safetensors-oriented code and do not import the upstream LittleBit runtime.
- The source-level exact-line screening found no shared non-empty implementation lines of 28 or more characters in the compared files. The local implementation reproduces the packed-factor layout and the scale-folded two-matrix representation, but its functions and implementation are distinct in the reviewed source.
- This is evidence of an independent reimplementation, not proof of full copyright clearance. It does not audit all upstream history, papers, model files, checkpoint metadata or patents. Keep method/format attribution; do not label the local POC CC BY-NC solely because it implements the published representation. Original POC code remains a candidate for the proposed Apache-2.0 scope only after contributor/rightsholder clearance.

The target model is a separate artifact: [`LittleBitLLM/littlebit-qwen3-8b-0.55bpw`](https://huggingface.co/LittleBitLLM/littlebit-qwen3-8b-0.55bpw) declares CC BY-NC 4.0, says it is an independent community release, and states the Qwen3 base-model license also applies. Carbide does not pin a checkpoint revision or hash and the POC does not bundle model weights. Keep that checkpoint external and non-commercial unless its exact artifact terms are separately cleared; also record the Qwen3 base model's license and the checkpoint revision/hash before extraction. The model artifact's restriction is not a blanket license for separately authored Carbide code.

The POC's current README non-commercial research constraint is retained as the operating rule for work using the restricted checkpoint. It is not being interpreted as an effective license grant for the POC source itself.
