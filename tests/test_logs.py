import logging

import pytest

from analyst import logs

# Fake values in the shape of real tokens. None of them is a real credential.
SAMPLES = [
    "sk-ant-api03-FAKEFAKEFAKEFAKE",
    "sk-proj-FAKEFAKEFAKEFAKEFAKE",
    "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKE",
    "ya29.a0FAKEFAKEFAKE",
    "1//0gFAKEFAKEFAKEFAKE",
    "IGAAFAKEFAKEFAKEFAKE",
    "EAAFAKEFAKEFAKEFAKE",
    "123456789:AAFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKEF",
]


@pytest.mark.parametrize("token", SAMPLES)
def test_mask_known_token_shapes(token):
    out = logs.mask(f"before {token} after")
    assert token not in out and out.startswith("before ") and out.endswith(" after")


def test_mask_tokens_in_urls():
    line = 'GET /auth/launch?token=abcdef0123456789&x=1 HTTP/1.1'
    assert logs.mask(line) == 'GET /auth/launch?token=***&x=1 HTTP/1.1'
    url = "https://api.telegram.org/bot123456789:AAFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKEF/getUpdates"
    assert "AAFAKE" not in logs.mask(url)


def test_mask_leaves_normal_text():
    text = "Views 1,234 on 2026-12-15 at 06:00:00, ratio 3.2x"
    assert logs.mask(text) == text


def test_setup_writes_masked_file_and_keeps_stdout_clean(tmp_path, capsys):
    path = logs.setup(log_file=tmp_path / "logs" / "backend.log")
    try:
        logging.getLogger("analyst.test").info("key is %s", SAMPLES[0])
        try:
            raise RuntimeError(f"failed with {SAMPLES[1]}")
        except RuntimeError:
            logging.getLogger("analyst.test").exception("job failed")
        for handler in logging.getLogger().handlers:
            handler.flush()
        written = path.read_text()
        captured = capsys.readouterr()
        assert "key is ***" in written and "job failed" in written
        assert SAMPLES[0] not in written and SAMPLES[1] not in written
        assert captured.out == ""
        assert "key is ***" in captured.err
    finally:
        logs.setup(to_file=False)
