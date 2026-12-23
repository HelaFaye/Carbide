#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0
"""ASan/UBSan control-flow regression for the pinned RKNPU MEM_SYNC ioctl.

The production ioctl body and its production inline range validator are
extracted from the pinned driver source. Only Linux/DRM service dependencies
are replaced with deterministic test doubles; this does not load a module or
touch an NPU device.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def extract_function(source: str, declaration: str) -> str:
    start = source.index(declaration)
    end = source.index("\n}", start) + 2
    return source[start:end]


def extract_enum(source: str, enum_name: str) -> str:
    match = re.search(
        rf"\benum\s+{re.escape(enum_name)}\s*\{{.*?\n\}};",
        source,
        flags=re.DOTALL,
    )
    if not match:
        raise ValueError(f"could not find {enum_name} in the pinned UAPI header")
    return match.group(0)


def main() -> int:
    if len(sys.argv) != 4:
        print(
            "usage: test-rknpu-mem-sync.py <rknpu_gem.c> "
            "<rknpu_gem.h> <rknpu_ioctl.h>",
            file=sys.stderr,
        )
        return 2

    gem_source_path, gem_header_path, ioctl_header_path = map(Path, sys.argv[1:])
    gem_source = gem_source_path.read_text(encoding="utf-8")
    gem_header = gem_header_path.read_text(encoding="utf-8")
    ioctl_header = ioctl_header_path.read_text(encoding="utf-8")

    ioctl = gem_source[
        gem_source.index("int rknpu_gem_sync_ioctl("):
        gem_source.index('MODULE_IMPORT_NS("DMA_BUF")')
    ]
    stats = sorted(set(re.findall(r"RKNPU_MEM_STAT_\w+", ioctl)))
    validator = extract_function(
        gem_header, "static inline bool rknpu_gem_sync_is_valid("
    )
    mem_type_enum = extract_enum(ioctl_header, "e_rknpu_mem_type")
    sync_mode_enum = extract_enum(ioctl_header, "e_rknpu_mem_sync_mode")

    prefix = r"""
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint64_t u64;
"""
    prefix += mem_type_enum + "\n" + sync_mode_enum + "\n"
    prefix += r"""
#define unlikely(x) (x)
#define DMA_BIDIRECTIONAL 0
#define DMA_TO_DEVICE 1
#define DMA_FROM_DEVICE 2
#define LOG_DEV_ERROR(...) ((void)0)

struct rknpu_device { int dummy; };
struct drm_device { void *dev_private; void *dev; };
struct drm_file { int dummy; };
struct drm_gem_object_funcs { int dummy; };
struct dma_buf_ops { int dummy; };
struct dma_buf { const struct dma_buf_ops *ops; void *priv; };
struct dma_buf_attachment { struct dma_buf *dmabuf; };
struct drm_gem_object {
    struct drm_device *dev;
    const struct drm_gem_object_funcs *funcs;
    struct dma_buf_attachment *import_attach;
    struct dma_buf *dma_buf;
};
struct rknpu_gem_object {
    struct drm_gem_object base;
    unsigned int flags;
    unsigned long size, dma_addr;
    bool pages_backed;
};
struct rknpu_mem_sync {
    unsigned int flags;
    u64 offset, size, obj_addr;
};

"""
    prefix += validator + "\n"
    prefix += r"""
static const struct drm_gem_object_funcs
    rknpu_gem_object_funcs = {0}, other_funcs = {1};
static const struct dma_buf_ops
    drm_gem_prime_dmabuf_ops = {0}, foreign_ops = {1};
static bool mem_profile;
static int puts_count, core_calls, begin_calls, end_calls, core_ret, begin_ret;
static struct rknpu_gem_object *lookup;
static unsigned long observed_offset, observed_size;
static unsigned int observed_flags;

static u64 ktime_get_ns(void) { return 0; }
static void rknpu_mem_stat_add(struct rknpu_device *d, int stat, u64 n)
{
    (void)d; (void)stat; (void)n;
}
static struct rknpu_gem_object *
rknpu_gem_object_find_token(struct drm_device *d, struct drm_file *f, u64 t)
{
    (void)d; (void)f; (void)t; return lookup;
}
static void rknpu_gem_object_put(struct drm_gem_object *o)
{
    (void)o; puts_count++;
}

/* Match Linux v6.18's PRIME-export identity guard without dereferencing a
 * foreign dma_buf private pointer unless its ops identify a DRM GEM export. */
static bool drm_gem_is_prime_exported_dma_buf(
    struct drm_device *dev, struct dma_buf *dma_buf)
{
    struct drm_gem_object *obj = dma_buf->priv;
    return dma_buf->ops == &drm_gem_prime_dmabuf_ops &&
           obj && obj->dev == dev;
}
#define to_rknpu_obj(x) ((struct rknpu_gem_object *)(x))
static int rknpu_gem_sync_core_maps(
    struct rknpu_gem_object *o, unsigned int flags,
    unsigned long offset, unsigned long size)
{
    core_calls++;
    if (!size && offset >= o->size)
        return -EIO;
    observed_flags = flags;
    observed_offset = offset;
    observed_size = size;
    return core_ret;
}
static int dma_buf_begin_cpu_access(struct dma_buf *b, int dir)
{
    (void)b; (void)dir; begin_calls++; return begin_ret;
}
static int dma_buf_end_cpu_access(struct dma_buf *b, int dir)
{
    (void)b; (void)dir; end_calls++; return 0;
}
static void dma_sync_single_range_for_device(
    void *d, unsigned long addr, u64 offset, u64 size, int dir)
{
    (void)d; (void)addr; (void)offset; (void)size; (void)dir;
}
static void dma_sync_single_range_for_cpu(
    void *d, unsigned long addr, u64 offset, u64 size, int dir)
{
    (void)d; (void)addr; (void)offset; (void)size; (void)dir;
}
"""
    main_body = r"""
static int test_validator_edge(int which)
{
    u32 flags = RKNPU_MEM_SYNC_TO_DEVICE;
    u64 offset = 0, size = 0;
    size_t object_size = 256;
    bool expected = false;

    switch (which) {
    case 20: offset = 0; size = 0; expected = true; break;
    case 21: offset = 256; size = 0; expected = true; break;
    case 22: offset = 257; size = 0; expected = false; break;
    case 23: offset = 255; size = 1; expected = true; break;
    case 24: offset = 255; size = 2; expected = false; break;
    case 25: offset = 1; size = UINT64_MAX; expected = false; break;
    case 26: flags = 0; offset = 0; size = 0; expected = false; break;
    case 27: flags = 4; offset = 0; size = 0; expected = false; break;
    default: return 2;
    }

    bool actual = rknpu_gem_sync_is_valid(flags, offset, size, object_size);
    printf("validator-case=%d flags=%u offset=%llu size=%llu %s\n",
           which, flags, (unsigned long long)offset,
           (unsigned long long)size,
           actual == expected ? "PASS" : "FAIL");
    return actual == expected ? 0 : 1;
}

int main(int argc, char **argv)
{
    int which = argc > 1 ? atoi(argv[1]) : 0;
    if (which >= 20)
        return test_validator_edge(which);

    struct rknpu_device device = {0};
    struct drm_device dev = {&device, 0}, other = {&device, 0};
    struct drm_file file = {0};
    struct rknpu_gem_object exporter = {
        .base = {.dev = &dev, .funcs = &rknpu_gem_object_funcs},
        .flags = RKNPU_MEM_CACHEABLE, .size = 256,
        .dma_addr = 4096, .pages_backed = true
    };
    void *tiny = malloc(1);
    struct dma_buf db = {.ops = &foreign_ops, .priv = tiny};
    struct dma_buf_attachment attach = {.dmabuf = &db};
    struct rknpu_gem_object imported = {
        .base = {.dev = &dev, .import_attach = &attach, .dma_buf = &db},
        .size = 256
    };
    struct rknpu_mem_sync args = {
        .flags = RKNPU_MEM_SYNC_TO_DEVICE,
        .offset = 64, .size = 64, .obj_addr = 1
    };
    lookup = &imported;

    int expected = -EOPNOTSUPP;
    int expected_core = 0, expected_begin = 0, expected_end = 0;

    switch (which) {
    case 0: break; /* foreign one-byte private object */
    case 1: db.priv = NULL; break;
    case 2: db.priv = (void *)1; break;
    case 3:
        db.ops = &drm_gem_prime_dmabuf_ops; db.priv = &exporter.base;
        exporter.base.dev = &other; break;
    case 4:
        db.ops = &drm_gem_prime_dmabuf_ops; db.priv = &exporter.base;
        exporter.base.funcs = &other_funcs; break;
    case 5:
        db.ops = &drm_gem_prime_dmabuf_ops; db.priv = &exporter.base;
        expected = 0; expected_core = 1; break;
    case 6:
        args.offset = 0; args.size = 256;
        expected = 0; expected_begin = expected_end = 1; break;
    case 7:
        args.offset = 0; args.size = 256; begin_ret = -EIO;
        expected = -EIO; expected_begin = 1; break;
    case 8:
        imported.base.import_attach = NULL; imported.flags = RKNPU_MEM_CACHEABLE;
        imported.dma_addr = 4096; imported.pages_backed = true;
        expected = 0; expected_core = 1; break;
    case 9:
        imported.base.import_attach = NULL; imported.flags = RKNPU_MEM_CACHEABLE;
        expected = -ENXIO; break;
    case 10:
        db.ops = &drm_gem_prime_dmabuf_ops; db.priv = &exporter.base;
        core_ret = -EIO; expected = -EIO; expected_core = 1; break;
    case 11: attach.dmabuf = NULL; break;
    case 12: args.flags = 8; expected = -EINVAL; break;
    case 13:
        db.ops = &drm_gem_prime_dmabuf_ops; db.priv = &exporter.base;
        args.flags = RKNPU_MEM_SYNC_TO_DEVICE | RKNPU_MEM_SYNC_FROM_DEVICE;
        expected = 0; expected_core = 1; break;
    case 14: args.offset = 0; args.size = 0; expected = 0; break;
    case 15: args.offset = 256; args.size = 0; expected = 0; break;
    case 16:
        imported.base.import_attach = NULL; imported.flags = RKNPU_MEM_CACHEABLE;
        imported.dma_addr = 4096; imported.pages_backed = true;
        args.offset = 256; args.size = 0; expected = 0; break;
    case 17: args.flags = 8; args.size = 0; expected = -EINVAL; break;
    case 18: args.offset = 257; args.size = 0; expected = -EINVAL; break;
    case 19: args.offset = 0; args.size = 257; expected = -EINVAL; break;
    default: return 2;
    }

    int ret = rknpu_gem_sync_ioctl(&dev, &args, &file);
    bool ok = ret == expected && puts_count == 1 &&
              core_calls == expected_core &&
              begin_calls == expected_begin && end_calls == expected_end;
    if (core_calls)
        ok = ok && observed_flags == args.flags &&
             observed_offset == args.offset && observed_size == args.size;

    printf("ioctl-case=%d ret=%d puts=%d core=%d begin=%d end=%d %s\n",
           which, ret, puts_count, core_calls, begin_calls, end_calls,
           ok ? "PASS" : "FAIL");
    free(tiny);
    return ok ? 0 : 1;
}
"""
    cpp = prefix + "\nenum {" + ",".join(stats) + "};\n" + ioctl + "\n" + main_body
    with tempfile.TemporaryDirectory(prefix="carbide-rknpu-memsync-") as temp:
        out = Path(temp)
        c_file = out / "mem_sync_regression.c"
        binary = out / "mem_sync_regression"
        c_file.write_text(cpp, encoding="utf-8")
        compiler = os.environ.get("CC", "cc")
        subprocess.run(
            [
                compiler, "-std=c11", "-O1", "-g",
                "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                str(c_file), "-o", str(binary),
            ],
            check=True,
        )

        failures = 0
        for case in range(28):
            result = subprocess.run(
                [str(binary), str(case)],
                capture_output=True,
                text=True,
                env={
                    **os.environ,
                    "ASAN_OPTIONS": "detect_leaks=0",
                    "UBSAN_OPTIONS": "halt_on_error=1",
                },
            )
            output = result.stdout + result.stderr
            print(output, end="" if output.endswith("\n") else "\n")
            failures += result.returncode != 0

        print(f"PASS: {28 - failures}/28 RKNPU MEM_SYNC cases passed")
        return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
