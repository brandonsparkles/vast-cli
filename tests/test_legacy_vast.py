"""Regression tests for the deprecated standalone ``vast.py`` client."""

import importlib.util
import json
import os
import shlex
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


@pytest.fixture(scope="module")
def legacy_vast(tmp_path_factory):
    """Load vast.py without touching the user's real configuration paths."""
    return load_legacy_vast(tmp_path_factory.mktemp("legacy-vast-home"))


def load_legacy_vast(temp_home):
    module_path = Path(__file__).parents[1] / "vast.py"
    original_expanduser = os.path.expanduser
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("XDG_CONFIG_HOME", str(temp_home / ".config"))
        monkeypatch.setenv("XDG_CACHE_HOME", str(temp_home / ".cache"))
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: temp_home))
        monkeypatch.setattr(
            os.path,
            "expanduser",
            lambda path: str(temp_home / path[2:])
            if path.startswith("~/")
            else original_expanduser(path),
        )
        spec = importlib.util.spec_from_file_location("legacy_vast", module_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

    return module


def test_http_request_adds_bearer_header_when_headers_are_omitted(legacy_vast):
    args = SimpleNamespace(api_key="secret", retry=1, explain=False, curl=False)
    legacy_vast.ARGS = args
    response = SimpleNamespace(status_code=200)

    with patch.object(legacy_vast.requests.Session, "send", return_value=response) as send:
        result = legacy_vast.http_get(args, "https://example.test/api/v0/instances")

    prepared_request = send.call_args.args[0]
    assert result is response
    assert prepared_request.headers["Authorization"] == "Bearer secret"
    assert "api_key" not in prepared_request.url


def test_http_request_adds_bearer_header_when_headers_are_empty(legacy_vast):
    # library-style callers pass the module-level `headers` global, which is
    # empty when main() never ran; they used to rely on the api_key query param
    args = SimpleNamespace(api_key="secret", retry=1, explain=False, curl=False)
    legacy_vast.ARGS = args
    response = SimpleNamespace(status_code=200)

    with patch.object(legacy_vast.requests.Session, "send", return_value=response) as send:
        legacy_vast.http_get(
            args,
            "https://example.test/api/v0/instances",
            headers={},
        )

    prepared_request = send.call_args.args[0]
    assert prepared_request.headers["Authorization"] == "Bearer secret"
    assert "api_key" not in prepared_request.url


def test_http_request_preserves_explicit_headers(legacy_vast):
    args = SimpleNamespace(api_key="secret", retry=1, explain=False, curl=False)
    legacy_vast.ARGS = args
    response = SimpleNamespace(status_code=200)
    explicit_headers = {"Authorization": "Bearer override"}

    with patch.object(legacy_vast.requests.Session, "send", return_value=response) as send:
        legacy_vast.http_get(
            args,
            "https://example.test/api/v0/instances",
            headers=explicit_headers,
        )

    prepared_request = send.call_args.args[0]
    assert prepared_request.headers["Authorization"] == "Bearer override"


def test_http_request_does_not_retry_search_quota_429(legacy_vast):
    args = SimpleNamespace(api_key="secret", retry=3, explain=False, curl=False)
    legacy_vast.ARGS = args
    response = SimpleNamespace(status_code=429, json=lambda: {"error": "search_quota_exceeded"})

    with patch.object(legacy_vast.requests.Session, "send", return_value=response) as send:
        result = legacy_vast.http_post(args, "https://example.test/api/v0/bundles/")

    assert result is response
    assert send.call_count == 1


def test_http_request_waits_retry_after_on_429(legacy_vast):
    args = SimpleNamespace(api_key="secret", retry=3, explain=False, curl=False)
    legacy_vast.ARGS = args
    limited = SimpleNamespace(status_code=429, headers={"Retry-After": "2"}, json=lambda: {})
    ok = SimpleNamespace(status_code=200)

    with patch.object(legacy_vast.requests.Session, "send", side_effect=[limited, ok]), \
         patch.object(legacy_vast.time, "sleep") as sleep:
        result = legacy_vast.http_get(args, "https://example.test/api/v0/instances")

    assert result is ok
    sleep.assert_called_once_with(2.0)


@pytest.mark.parametrize("verb, payload", [("GET", None), ("POST", {"label": "team's test & demo"})])
def test_curl_preview_quotes_arguments_without_session_headers(legacy_vast, capsys, verb, payload):
    args = SimpleNamespace(api_key="preview-secret", retry=1, explain=False, curl=True)
    legacy_vast.ARGS = args
    url = "https://example.test/api/v0/instances"
    with patch.object(legacy_vast.requests.Session, "send") as send, pytest.raises(SystemExit) as stopped:
        legacy_vast.http_request(verb, args, url, json_data=payload)
    assert stopped.value.code == 0
    send.assert_not_called()
    command = shlex.split(capsys.readouterr().out)
    expected = ["curl", "-X", verb]
    if payload:
        expected.extend(["-H", "Content-Type: application/json", "--data-raw", json.dumps(payload)])
    assert command == [*expected, url]


@pytest.mark.parametrize("curl", [False, True])
def test_explain_never_prints_the_bearer_credential(legacy_vast, capsys, curl):
    # spk-c7b8141775dd: --explain printed the Authorization header, with or without --curl.
    args = SimpleNamespace(api_key="synthetic-secret-key", retry=1, explain=True, curl=curl)
    legacy_vast.ARGS = args
    url = "https://example.test/api/v0/instances"
    ok = SimpleNamespace(status_code=200)
    with patch.object(legacy_vast.requests.Session, "send", return_value=ok) as send:
        if curl:
            with pytest.raises(SystemExit):
                legacy_vast.http_request("GET", args, url)
        else:
            assert legacy_vast.http_request("GET", args, url) is ok
            # The redaction is display-only: the request that is sent still authenticates.
            assert send.call_args.args[0].headers["Authorization"] == "Bearer synthetic-secret-key"
    output = capsys.readouterr().out
    assert "synthetic-secret-key" not in output
    assert '"Authorization": "<redacted>"' in output


@pytest.mark.parametrize("explain,curl", [(True, False), (False, True), (True, True)])
def test_diagnostics_redact_nested_body_and_url(legacy_vast, capsys, explain, curl):
    args = SimpleNamespace(api_key="fake-header-value", retry=1, explain=explain, curl=curl,
                           url="https://example.test")
    legacy_vast.ARGS = args
    url = legacy_vast.apiurl(args, "/instances", {"api_key": "fake-query-value", "owner": "me"})
    body = {
        "label": "demo instance",
        "configuration": [{"API-Key": "fake-nested-value", "enabled": True}],
        "env": {"CUSTOM": "fake-env-value"},
        "image_login": "-u test-user -p fake-registry-value",
    }
    ok = SimpleNamespace(status_code=200)

    with patch.object(legacy_vast.requests.Session, "send", return_value=ok) as send:
        if curl:
            with pytest.raises(SystemExit) as stopped:
                legacy_vast.http_request("PUT", args, url, json_data=body)
            assert stopped.value.code == 0
            send.assert_not_called()
        else:
            assert legacy_vast.http_request("PUT", args, url, json_data=body) is ok
            request = send.call_args.args[0]
            assert request.headers["Authorization"] == "Bearer fake-header-value"
            assert request.url == url
            assert json.loads(request.body) == body

    output = capsys.readouterr().out
    assert "fake-" not in output
    assert "demo instance" in output
    assert "owner=me" in output
    assert "<redacted>" in output


def test_subaccount_explain_redacts_password_before_request(legacy_vast, capsys):
    args = SimpleNamespace(email="demo@example.test", username="demo", password="fake-password-value",
                           type="host", explain=True)
    with patch.object(legacy_vast.requests.Session, "send") as send:
        legacy_vast.create__subaccount(args)
    send.assert_not_called()
    output = capsys.readouterr().out
    assert "fake-password-value" not in output
    assert "'password': '<redacted>'" in output
    assert "demo@example.test" in output


def test_standalone_preview_hides_values_without_package_helper(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "vastai._request_preview", None)
    legacy_vast = load_legacy_vast(tmp_path)
    args = SimpleNamespace(api_key="fake-header-value", retry=1, explain=True, curl=True)
    legacy_vast.ARGS = args
    url = "https://test:fake-userinfo@example.test/instances?anything=fake-query-value"

    with patch.object(legacy_vast.requests.Session, "send") as send, pytest.raises(SystemExit):
        legacy_vast.http_request("PUT", args, url, json_data={"unrecognized": {"key": "fake-body-value"}})
    send.assert_not_called()
    output = capsys.readouterr().out
    assert "fake-" not in output
    assert "https://example.test/instances" in output
    assert '"unrecognized": "<redacted>"' in output


def test_gpu_catalog_only_requested_for_launch(tmp_path):
    with patch("requests.get") as lookup:
        module = load_legacy_vast(tmp_path)
        module.CACHE_FILE = str(tmp_path / "gpu_names_cache.json")
        launch = module.parser.subparsers_.choices["launch instance"]
        assert "Test_GPU" not in launch.format_help()
        lookup.assert_not_called()
        lookup.return_value.json.return_value = {"gpu_names": ["Test GPU"]}
        module._validate_launch_gpu("Test_GPU")
        lookup.assert_called_once()
        assert lookup.call_args.kwargs["timeout"] == 10
        with pytest.raises(SystemExit) as error:
            module._validate_launch_gpu("Wrong_GPU")
        assert error.value.code == 2
        assert "Test_GPU" in launch.format_help()
        lookup.assert_called_once()


@pytest.mark.parametrize(
    "command, method",
    [
        ("create__endpoint", "POST"),
        ("reports", "GET"),
        ("search__benchmarks", "GET"),
        ("search__invoices", "GET"),
        ("set__user", "PUT"),
        ("defrag__machines", "PUT"),
    ],
)
def test_legacy_commands_honour_curl_preview(legacy_vast, tmp_path, capsys, command, method):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"email": "demo@example.test"}))
    args = SimpleNamespace(
        api_key="preview-secret", retry=1, explain=False, curl=True,
        url="https://example.test",
        min_load=0, min_cold_load=0, target_util=0, cold_mult=0, cold_workers=1,
        max_workers=1, endpoint_name="demo", max_queue_time=0, target_queue_time=0,
        inactivity_timeout=0, auto_instance=False,
        id=42, query=None, IDs=[1, 2], file=str(profile),
    )
    legacy_vast.ARGS = args
    with patch.object(legacy_vast.requests.Session, "send") as send, \
         patch.object(legacy_vast.requests, "post") as direct_post, \
         patch.object(legacy_vast.requests, "put") as direct_put, \
         patch.object(legacy_vast.requests, "get") as direct_get, \
         pytest.raises(SystemExit) as stopped:
        getattr(legacy_vast, command)(args)
    assert stopped.value.code == 0
    send.assert_not_called()
    direct_post.assert_not_called()
    direct_put.assert_not_called()
    direct_get.assert_not_called()
    output = capsys.readouterr().out.strip()
    assert shlex.split(output)[:3] == ["curl", "-X", method]
    assert "preview-secret" not in output


@pytest.mark.parametrize("retry, exit_code", [("2", 0), ("0", 2), ("-1", 2), ("invalid", 2)])
def test_retry_option_on_command_preview(tmp_path, monkeypatch, capsys, retry, exit_code):
    cli = load_legacy_vast(tmp_path)
    monkeypatch.setattr(sys, "argv", [
        "vast.py", "reports", "42", "--raw", "--curl", "--retry", retry,
        "--url", "https://example.test", "--api-key", "synthetic",
    ])
    with patch.object(cli.requests.Session, "send") as send, pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == exit_code
    send.assert_not_called()
    output = capsys.readouterr()
    if exit_code == 0:
        assert "curl -X GET" in output.out
    else:
        assert "--retry" in output.err


@pytest.mark.parametrize("variable", ["REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"])
def test_request_honors_custom_ca_bundle(legacy_vast, monkeypatch, variable):
    monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)
    monkeypatch.setenv(variable, "/synthetic/ca.pem")
    args = SimpleNamespace(api_key="synthetic", retry=1, explain=False, curl=False)
    legacy_vast.ARGS = args
    with patch.object(legacy_vast.requests.Session, "send", return_value=SimpleNamespace(status_code=200)) as send:
        legacy_vast.http_get(args, "https://example.test")
    assert send.call_args.kwargs["verify"] == "/synthetic/ca.pem"


def _schedule_args(**extra):
    args = SimpleNamespace(
        api_key="synthetic", retry=1, explain=False, curl=False, url="https://example.test",
        id=42, price=0.5, COMMAND="ls", schedule="DAILY", day=None, hour=3,
        start_date="2030-01-01 12:00:00 AM", end_date="2030-01-08 12:00:00 AM",
    )
    for key, value in extra.items():
        setattr(args, key, value)
    return args


@pytest.mark.parametrize("command", ["change__bid", "execute", "reboot__instance"])
def test_schedule_creates_job_without_running_command_now(legacy_vast, command):
    args = _schedule_args()
    legacy_vast.ARGS = args
    sent = []

    def fake_send(self, prepared, **kwargs):
        sent.append((prepared.method, prepared.url))
        return SimpleNamespace(status_code=200)

    with patch.object(legacy_vast.requests.Session, "send", fake_send):
        getattr(legacy_vast, command)(args)

    assert len(sent) == 1
    assert sent[0][0] == "POST"
    assert sent[0][1].endswith("/commands/schedule_job/")


@pytest.mark.parametrize("command", ["change__bid", "execute", "reboot__instance"])
def test_schedule_honours_curl_preview(legacy_vast, command, capsys):
    args = _schedule_args(curl=True)
    legacy_vast.ARGS = args
    with patch.object(legacy_vast.requests.Session, "send") as send, \
         patch.object(legacy_vast.requests, "post") as direct_post, \
         patch.object(legacy_vast.requests, "put") as direct_put, \
         pytest.raises(SystemExit) as stopped:
        getattr(legacy_vast, command)(args)
    assert stopped.value.code == 0
    send.assert_not_called()
    direct_post.assert_not_called()
    direct_put.assert_not_called()
    output = capsys.readouterr().out.strip()
    assert shlex.split(output)[:3] == ["curl", "-X", "POST"]
    assert "schedule_job" in output
