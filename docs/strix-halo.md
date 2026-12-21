# Strix Halo (Ryzen AI Max) settings for local AI

What matters when a Ryzen AI Max+ 395 / Radeon 8060S (gfx1151) machine with 128 GB of unified memory runs
large models. Hikma's **Health → Strix Halo tuning** section checks each item on your machine.

Most of this is community measurement, not AMD guidance; where they differ, AMD's value is given and the rest
is marked. Last reviewed December 2026. Corrections with sources are very welcome.

## Memory: let Linux share it, don't reserve it

The CPU and GPU share one pool of RAM. The GPU can use it in two ways:

- **VRAM reserved by the BIOS** ("UMA frame buffer"): taken from the operating system permanently.
- **GTT**: ordinary system memory the GPU borrows on demand, up to a kernel limit.

| Setting | Recommended | How to check | Source |
|---|---|---|---|
| BIOS UMA / VRAM size | the minimum, 512 MB | `cat /sys/class/drm/card*/device/mem_info_vram_total` | [AMD](https://rocm.docs.amd.com/en/develop/reference/system-optimization/rdna3-5.html), [strixhalo.wiki](https://strixhalo.wiki/AI/AI_Capabilities_Overview) |
| `ttm.pages_limit` (kernel command line) | 120 GiB = `31457280` on a 128 GB machine; keep 4–8 GiB for the system. Counted in 4 KiB pages. | `cat /sys/module/ttm/parameters/pages_limit`, `mem_info_gtt_total` | [AMD](https://rocm.docs.amd.com/en/latest/how-to/system-optimization/strixhalo.html), [wiki](https://strixhalo.wiki/AI/AI_Capabilities_Overview), [kyuz0](https://strix-halo-toolboxes.com) |
| `ttm.page_pool_size` | leave unset (or equal to `pages_limit` on an AI-only box) | `/sys/module/ttm/parameters/page_pool_size` | [wiki](https://strixhalo.wiki/AI/AI_Capabilities_Overview) |
| `amdgpu.gttsize` | don't use it: deprecated, `ttm.pages_limit` replaces it | `/proc/cmdline` | [Jeff Geerling](https://www.jeffgeerling.com/blog/2025/increasing-vram-allocation-on-amd-ai-apus-under-linux/), [Level1Techs](https://forum.level1techs.com/t/rocm-can-only-use-half-of-the-unified-memory-on-my-strix-halo/253152) |
| `amd_iommu=off` | not recommended: about 2% faster token generation, but it **disables the NPU** and DMA protection | `/proc/cmdline` | [lhl benchmarks](https://github.com/lhl/strix-halo-testing), [kyuz0](https://strix-halo-toolboxes.com) |

Without `ttm.pages_limit`, the GPU can use only about half of the memory.

**Running out of memory freezes the machine.** GTT memory can't be swapped, so when models fill it the whole
system stalls. Keep the TTM limit below total RAM, run a memory guard (earlyoom, nohang or systemd-oomd)
with absolute thresholds, and let Hikma's load check refuse a model that would not fit.

## Kernel, firmware and ROCm

| Item | Recommended | How to check | Source |
|---|---|---|---|
| Kernel | Ubuntu OEM 6.14.0-1018+, HWE 6.17.0-19+, otherwise 6.18.4+ (KFD compute fixes) | `uname -r` | [AMD](https://rocm.docs.amd.com/en/develop/reference/system-optimization/rdna3-5.html) |
| ROCm (only if llama.cpp uses ROCm/HIP) | 7.2.1–7.2.4, 7.14.x, 10.0.0 or 10.1.0; not 7.1.x or 6.4.x | `/opt/rocm/.info/version` | [AMD support matrix](https://rocm.docs.amd.com/en/develop/reference/system-optimization/rdna3-5.html) |
| MES firmware | new enough that the kernel doesn't print "MES FW version must be >= 0x7f"; update `linux-firmware` | `journalctl -k -b \| grep MES` | [Launchpad #2129150](https://bugs.launchpad.net/ubuntu/+source/linux-firmware/+bug/2129150) |
| GPU hangs | none: "ring … timeout", "MES failed to respond", "GPU reset" in the kernel log are signs of driver or firmware trouble | Hikma scans this run and the previous one | [Red Hat](https://bugzilla.redhat.com/show_bug.cgi?id=2457514), [Framework forum](https://community.frame.work/t/strix-halo-gfx1151-gfx-ring-timeout-under-mundane-gl-load/82310) |

A sudden power-off with nothing in the log can also come from the GPU hanging the whole chip. Hikma marks
runs that ended without a shutdown on the Hardware page and alerts you when the machine comes back.

## llama.cpp

- **Backend:** Vulkan (RADV) is the most stable choice and is fast for token generation; ROCm can be faster at
  very long contexts. AMD discontinued the AMDVLK Vulkan driver in 2025, so use RADV.
  ([kyuz0 toolboxes](https://github.com/kyuz0/amd-strix-halo-toolboxes), [AMDVLK end of life](https://www.gamingonlinux.com/2025/09/amdvlk-has-been-discontinued-as-amd-are-throwing-their-full-support-behind-radv))
- **Flags** (in the `[*]` section of the router presets file):
  - `flash-attn = on`
  - `n-gpu-layers = all`
  - with ROCm, turn off memory-mapped loading (`load-mode = none`, or `no-mmap = true` on older builds).
    With mmap on, ROCm loads models larger than half the RAM very slowly.
  - a larger `ubatch-size` can speed up prompt reading but uses more memory.
  ([server README](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md), [wiki](https://strixhalo.wiki/AI/AI_Capabilities_Overview))
- **Router mode:** `/metrics` and `/slots` take a `?model=` argument; query only the loaded model.
  ([discussion #19197](https://github.com/ggml-org/llama.cpp/discussions/19197))

Reference speeds (prompt / generation, tokens per second, Framework Desktop):

| Model | Backend | Prompt (pp512) | Generation (tg128) |
|---|---|---|---|
| Qwen3-30B-A3B Q4_K_XL | Vulkan RADV | ~755 | ~85 |
| Qwen3-30B-A3B Q4_K_XL | ROCm (tuned) | ~659 | ~68 |
| gpt-oss-120B MXFP4 | Vulkan (AMDVLK) | ~431 | ~34 |
| 70B dense, 4-bit | | | ~5 |

Sources: [kyuz0 performance](https://github.com/kyuz0/strixhalo-homelab), [lhl](https://github.com/lhl/strix-halo-testing).
Use Hikma's **Chat → Speed tests** to compare your own models over time.

## Power and temperature

- The power reading from `amdgpu` (`power1_average`) is the **whole chip**, CPU and GPU together. Hikma labels it
  "SoC power". ([kernel docs](https://docs.kernel.org/gpu/amdgpu/thermal.html))
- The `performance` power profile gives a few percent more prompt speed; generation speed barely changes.
  cTDP ranges from 45 W to 120 W depending on the machine; 120 W helps models of 7B and up.
  ([kernel ABI](https://docs.kernel.org/userspace-api/sysfs-platform_profile.html), [Framework forum](https://community.frame.work/t/framework-desktop-tdp-ryzen-ai-max-385-395/75259))
- With Secure Boot on, kernel lockdown stops tools like `ryzenadj` from reading or changing power limits.
