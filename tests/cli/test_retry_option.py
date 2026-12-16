"""--retry must be a positive count: zero or fewer skips VastClient's request loop and returns None."""
import argparse
import sys

import pytest

from vastai.cli.main import main, positive_retry_count


def test_positive_counts_are_accepted():
    assert positive_retry_count("1") == 1
    assert positive_retry_count("3") == 3


@pytest.mark.parametrize("value", ["0", "-1"])
def test_nonpositive_counts_are_refused(value):
    with pytest.raises(argparse.ArgumentTypeError):
        positive_retry_count(value)


def test_main_exits_with_a_usage_error_before_any_request(monkeypatch, capsys):
    # main() registers the global options on a module-level parser, so it can run once per process.
    monkeypatch.setenv("VASTAI_NO_UPDATE_CHECK", "1")
    monkeypatch.setattr(sys, "argv", ["vastai", "--retry", "0", "show", "instances"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "Retry limit must be positive" in capsys.readouterr().err
