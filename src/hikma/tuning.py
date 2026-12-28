"""Strix Halo tuning checks: firmware, kernel, ROCm and llama.cpp settings that matter for local AI.

Each check is a small pure function of text or numbers (easy to test with fixtures), wrapped by
``checks()``, which reads the real values from /proc, /sys, the journal and the llama.cpp presets.
Sources for every recommendation are listed in docs/strix-halo.md.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .config import LLAMA_DIR, LLAMA_INI
from .util import read, run

GIB = 2**30
PAGE = 4096
DOC = "docs/strix-halo.md"

# ROCm releases AMD lists as supported on Strix Halo (gfx1151) kernels; 7.1.x and 6.4.x are not
ROCM_OK = re.compile(r"^(7\.2\.[1-4]|7\.14\.\d+|10\.0\.0|10\.1\.0)\b")
HANG = re.compile(r"ring \S+ timeout|MES failed to respond|GPU reset begin|GPU reset succeeded|MODE2 reset|amdgpu.*device lost", re.I)


def item(name, ok, detail, fix=None) -> dict:
    return {"group": "Strix Halo tuning", "name": name, "ok": ok, "detail": detail, "fix": fix, "doc": DOC}


# ---------- pure checks (tested in tests/test_tuning.py) ----------


def is_strix_halo(cpuinfo: str, gfx_target: str | None = None) -> bool:
    return bool(re.search(r"Ryzen AI MAX", cpuinfo, re.I)) or (gfx_target or "").startswith("gfx1151")


def cmdline_params(cmdline: str) -> dict[str, str]:
    out = {}
    for tok in cmdline.split():
        k, _, v = tok.partition("=")
        out[k] = v
    return out


def check_vram(vram_bytes: int | None) -> dict:
    if vram_bytes is None:
        return item("Firmware VRAM reservation", None, "no AMD GPU memory reading")
    gb = vram_bytes / GIB
    if vram_bytes <= 1.1 * GIB:
        return item("Firmware VRAM reservation", True, f"{vram_bytes / 2**20:.0f} MB (minimum: the rest is shared as GTT)")
    return item(
        "Firmware VRAM reservation",
        None,
        f"{gb:.0f} GiB reserved in the BIOS and lost to the system",
        "Set UMA/VRAM to the minimum (512 MB) in the BIOS; Linux shares memory with the GPU on demand (GTT)",
    )


def check_ttm(pages_limit: int | None, ram_bytes: int) -> dict:
    if not pages_limit:
        return item(
            "GPU memory limit (TTM)",
            None,
            "ttm.pages_limit is not set: the GPU can use only about half the memory",
            "Add ttm.pages_limit=31457280 (120 GiB) to the kernel command line on a 128 GB machine",
        )
    limit = pages_limit * PAGE
    left = ram_bytes - limit
    detail = f"{limit / GIB:.0f} GiB for the GPU, {left / GIB:.0f} GiB always left for the system"
    if left < 4 * GIB:
        return item("GPU memory limit (TTM)", False, detail, "Leave at least 4–8 GiB for the system; 120 GiB (31457280 pages) on 128 GB")
    if limit < 0.6 * ram_bytes:
        return item("GPU memory limit (TTM)", None, detail, "Large models need more: 120 GiB (31457280 pages) is common on 128 GB")
    return item("GPU memory limit (TTM)", True, detail)


def check_gttsize(params: dict) -> dict:
    if "amdgpu.gttsize" in params:
        return item(
            "No deprecated amdgpu.gttsize",
            None,
            f"amdgpu.gttsize={params['amdgpu.gttsize']} is set",
            "It is deprecated; ttm.pages_limit replaces it. Remove it from the kernel command line.",
        )
    return item("No deprecated amdgpu.gttsize", True, "not set")


def check_iommu(params: dict, npu_present: bool) -> dict:
    if params.get("amd_iommu") == "off":
        return item(
            "NPU available",
            None,
            "amd_iommu=off disables the NPU and DMA protection for about 2% faster generation",
            "Remove amd_iommu=off unless you never use the NPU",
        )
    return item("NPU available", True if npu_present else None, "NPU found (/dev/accel)" if npu_present else "no NPU device found")


def parse_kernel(release: str) -> tuple[int, int, int, int]:
    """'6.14.0-1018-oem' -> (6, 14, 0, 1018)"""
    m = re.match(r"(\d+)\.(\d+)(?:\.(\d+))?(?:-(\d+))?", release)
    if not m:
        return (0, 0, 0, 0)
    return tuple(int(x or 0) for x in m.groups())  # type: ignore[return-value]


def check_kernel(release: str) -> dict:
    v = parse_kernel(release)
    oem = "oem" in release
    ok = v[:2] >= (6, 19) or (v[:3] >= (6, 18, 4)) or (oem and v[:2] == (6, 14) and v[3] >= 1018) or (v[:2] == (6, 17) and v[3] >= 19)
    return item(
        "Kernel has the Strix Halo compute fixes",
        ok,
        release,
        None if ok else "Use Ubuntu's OEM kernel 6.14.0-1018 or newer, HWE 6.17.0-19 or newer, or 6.18.4+ elsewhere",
    )


def check_rocm(version: str | None, backend: str) -> dict:
    if not version:
        return item(
            "ROCm version",
            True if backend != "rocm" else None,
            "not installed" + (f" (llama.cpp uses {backend})" if backend else ""),
            None if backend != "rocm" else "Install a supported ROCm (7.2.x, 7.14.x, 10.0 or 10.1)",
        )
    ok = bool(ROCM_OK.match(version))
    return item(
        "ROCm version", ok, version, None if ok else "Use a release AMD supports on Strix Halo: 7.2.1–7.2.4, 7.14.x, 10.0.0 or 10.1.0"
    )


def check_mes(kernel_log: str) -> dict:
    if re.search(r"MES FW version must be >=", kernel_log):
        return item(
            "GPU firmware (MES) new enough",
            False,
            "the kernel reports MES firmware older than 0x7f",
            "Update the linux-firmware package; old MES firmware can hang the GPU",
        )
    return item("GPU firmware (MES) new enough", True, "no warning from the kernel")


def hang_lines(kernel_log: str) -> list[str]:
    return [line.strip() for line in kernel_log.splitlines() if HANG.search(line)]


def check_hangs(this_boot: str, prev_boot: str) -> dict:
    now, before = hang_lines(this_boot), hang_lines(prev_boot)
    if not now and not before:
        return item("No GPU hangs or resets", True, "none in this run or the previous one")
    where = f"{len(now)} in this run" if now else ""
    where += (", " if now and before else "") + (f"{len(before)} in the previous run" if before else "")
    example = (now or before)[-1][:160]
    return item(
        "No GPU hangs or resets",
        False,
        f"{where}: {example}",
        "Check the kernel and firmware versions above; see Logs → Kernel for the full messages",
    )


def preset_flags(ini_text: str) -> dict[str, str]:
    """Settings from the [*] section of a llama.cpp router preset file."""
    flags, section = {}, None
    for line in ini_text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1]
        elif section == "*" and "=" in s and not s.startswith((";", "#")):
            k, _, v = s.partition("=")
            flags[k.strip()] = v.strip()
    return flags


def check_presets(flags: dict, backend: str) -> list:
    out = []
    fa = flags.get("flash-attn", "auto")
    out.append(
        item(
            "llama.cpp flash attention on",
            fa in ("on", "1", "true", "auto"),
            f"flash-attn = {fa}",
            None if fa in ("on", "1", "true", "auto") else "Set flash-attn = on in the [*] section of the presets file",
        )
    )
    ngl = flags.get("n-gpu-layers", flags.get("ngl", ""))
    full = ngl in ("all", "999", "99") or (ngl.isdigit() and int(ngl) >= 99)
    out.append(
        item(
            "llama.cpp runs every layer on the GPU",
            full or None,
            f"n-gpu-layers = {ngl or 'default'}",
            None if full else "Set n-gpu-layers = all",
        )
    )
    no_mmap = (
        flags.get("no-mmap") in ("1", "true", "on")
        or flags.get("mmap") in ("0", "false", "off")
        or flags.get("load-mode") in ("none", "read")
    )
    out.append(
        item(
            "llama.cpp loads models without mmap",
            True if no_mmap else None,
            "mmap is off" if no_mmap else "mmap is on (the default)",
            None
            if no_mmap
            else (
                "Set load-mode = none (no-mmap on older builds): with ROCm, mmap makes large models load very slowly"
                if backend == "rocm"
                else "Optional with Vulkan; with ROCm set load-mode = none"
            ),
        )
    )
    return out


def check_pressure(psi: str) -> dict:
    m = re.search(r"some avg10=([\d.]+) avg60=([\d.]+)", psi or "")
    if not m:
        return item("No memory pressure", None, "no pressure readings (/proc/pressure/memory)")
    a60 = float(m.group(2))
    return item(
        "No memory pressure",
        True if a60 < 5 else None if a60 < 20 else False,
        f"stalled on memory {a60:.1f}% of the last minute",
        None if a60 < 5 else "Unload a model or free ComfyUI memory; the machine freezes if memory runs out",
    )


# ---------- reading the machine ----------


def _gpu_dir() -> Path | None:
    for c in sorted(Path("/sys/class/drm").glob("card*/device")):
        if (c / "mem_info_vram_total").exists():
            return c
    return None


def llama_backend() -> str:
    names = {p.name.lower() for p in LLAMA_DIR.glob("*")} if LLAMA_DIR.exists() else set()
    if any("hip" in n or "rocm" in n for n in names):
        return "rocm"
    if any("vulkan" in n for n in names):
        return "vulkan"
    return ""


def checks() -> list[dict]:
    cpu = read("/proc/cpuinfo", "") or ""
    g = _gpu_dir()
    if not is_strix_halo(cpu):
        return [item("Strix Halo machine", None, "this is not a Ryzen AI Max (Strix Halo) machine, so these checks are skipped")]
    params = cmdline_params(read("/proc/cmdline", "") or "")
    ram = int((re.findall(r"MemTotal:\s+(\d+)", read("/proc/meminfo", "") or "") or [0])[0]) * 1024
    pages = read("/sys/module/ttm/parameters/pages_limit")
    vram = read(g / "mem_info_vram_total") if g else None
    rc, klog = run(["journalctl", "-k", "-b", "--no-pager", "-q", "-o", "cat"], timeout=20)
    rc, klog_prev = run(["journalctl", "-k", "-b", "-1", "--no-pager", "-q", "-o", "cat"], timeout=20)
    backend = llama_backend()
    out = [
        check_vram(int(vram) if vram and vram.isdigit() else None),
        check_ttm(int(pages) if pages and pages.isdigit() else None, ram),
        check_gttsize(params),
        check_iommu(params, any(Path("/dev/accel").glob("accel*")) if Path("/dev/accel").exists() else False),
        check_kernel(os.uname().release),
        check_rocm((read("/opt/rocm/.info/version") or "").strip() or None, backend),
        check_mes(klog or ""),
        check_hangs(klog or "", klog_prev if rc == 0 else ""),
        *check_presets(preset_flags(read(LLAMA_INI, "") or ""), backend),
        check_pressure(read("/proc/pressure/memory", "") or ""),
    ]
    return out
