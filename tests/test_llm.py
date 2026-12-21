import pytest

from hikma import llm


@pytest.mark.parametrize(
    "path,expected",
    [
        ("/m/Example-35B-A3B-Q8_0-00001-of-00003.gguf", ("Example-35B-A3B", "Q8_0")),
        ("/m/Example-Moe-95B-A7B-Preview-MXFP4.gguf", ("Example-Moe-95B-A7B-Preview", "MXFP4")),
        ("/m/Example-Chat-1.5-30B-Instruct-Q4_K_M.gguf", ("Example-Chat-1.5-30B-Instruct", "Q4_K_M")),
        ("/m/model.gguf", ("model", None)),
    ],
)
def test_full_name_splits_name_and_quant(path, expected):
    assert llm.full_name(path) == expected
