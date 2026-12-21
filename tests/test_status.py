from hikma import metrics, status


def test_gaps_become_empty_rows():
    rows = [[0, 1.0], [10, 2.0], [100, 3.0]]
    out = status.with_gaps(rows)
    assert out == [[0, 1.0], [10, 2.0], [20, None], [100, 3.0]]


def test_no_gap_for_regular_samples():
    rows = [[t, 1.0] for t in range(0, 100, 10)]
    assert status.with_gaps(rows) == rows


def test_metrics_text_format():
    s = {
        "machine": {
            "gpu": {"mem_used": 2 * 2**30, "mem_total": 112 * 2**30, "busy": 7, "power": 31.5},
            "ram": {"used": 1, "total": 2},
            "cpu": {"temp": 50},
        },
        "services": [{"name": "chat", "active": "active", "healthy": True}, {"name": "comfyui", "active": "inactive"}],
        "models": [{"id": "small", "name": 'Small "7B"', "status": "loaded"}],
        "comfy": {"running": False},
        "alerts": [],
    }
    text = metrics.render(s)
    assert "hikma_gpu_busy_percent 7" in text
    assert 'hikma_service_up{service="comfyui"} 0' in text
    assert 'hikma_model_loaded{model="small",name="Small \\"7B\\""} 1' in text
    assert "hikma_soc_power_watts 31.5" in text
    assert "hikma_gpu_memory_total_bytes 120259084288" in text  # whole bytes, not 1.2e+11
