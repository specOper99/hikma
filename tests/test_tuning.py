import pytest

from hikma import tuning

GIB = 2**30


def test_strix_halo_is_recognised():
    assert tuning.is_strix_halo("model name : AMD RYZEN AI MAX+ 395 w/ Radeon 8060S")
    assert not tuning.is_strix_halo("model name : AMD Ryzen 9 7950X")


@pytest.mark.parametrize(
    "pages,ok",
    [
        (31457280, True),  # 120 GiB of 128: recommended
        (29360128, True),  # 112 GiB
        (33554432, False),  # 128 GiB: nothing left for the system
        (8388608, None),  # 32 GiB: models are limited
        (None, None),  # not set: about half
    ],
)
def test_ttm_limit(pages, ok):
    assert tuning.check_ttm(pages, 128 * GIB)["ok"] is ok


def test_vram_reservation():
    assert tuning.check_vram(512 * 2**20)["ok"] is True
    assert tuning.check_vram(64 * GIB)["ok"] is None


@pytest.mark.parametrize(
    "release,ok",
    [
        ("6.14.0-1018-oem", True),
        ("6.14.0-1010-oem", False),
        ("6.17.0-19-generic", True),
        ("6.18.4", True),
        ("6.18.2", False),
        ("7.3.0-1007-oem", True),
        ("6.8.0-50-generic", False),
    ],
)
def test_kernel_versions(release, ok):
    assert tuning.check_kernel(release)["ok"] is ok


@pytest.mark.parametrize("version,ok", [("7.2.4", True), ("7.14.1", True), ("10.0.0", True), ("7.1.1", False), ("6.4.3", False)])
def test_rocm_versions(version, ok):
    assert tuning.check_rocm(version, "rocm")["ok"] is ok


def test_rocm_absent_is_fine_with_vulkan():
    assert tuning.check_rocm(None, "vulkan")["ok"] is True


def test_cmdline_flags():
    p = tuning.cmdline_params("ro quiet ttm.pages_limit=31457280 amdgpu.gttsize=126976 amd_iommu=off")
    assert tuning.check_gttsize(p)["ok"] is None
    assert tuning.check_iommu(p, npu_present=True)["ok"] is None
    assert tuning.check_iommu({}, npu_present=True)["ok"] is True


def test_gpu_hang_lines_are_found():
    log = "amdgpu: ring gfx_0.0.0 timeout, signaled seq=1\nnormal line\namdgpu: MES failed to respond to msg=REMOVE_QUEUE"
    assert len(tuning.hang_lines(log)) == 2
    assert tuning.check_hangs("", "")["ok"] is True
    assert tuning.check_hangs("", log)["ok"] is False


def test_presets_are_read_from_the_star_section():
    flags = tuning.preset_flags("[*]\nflash-attn = on\nn-gpu-layers = all\nload-mode = none\n\n[m]\nflash-attn = off\n")
    assert flags == {"flash-attn": "on", "n-gpu-layers": "all", "load-mode": "none"}
    assert all(c["ok"] is True for c in tuning.check_presets(flags, "rocm"))
    mmap = tuning.check_presets({"flash-attn": "on", "n-gpu-layers": "all"}, "rocm")[2]
    assert mmap["ok"] is None and "load-mode" in mmap["fix"]


def test_memory_pressure():
    assert tuning.check_pressure("some avg10=0.00 avg60=0.50 avg300=0.10 total=1")["ok"] is True
    assert tuning.check_pressure("some avg10=40.00 avg60=35.00 avg300=9.00 total=1")["ok"] is False
