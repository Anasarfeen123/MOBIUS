import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
import requests
from requests.adapters import HTTPAdapter

from app.engine import openlca_ipc


def test_library_versions_match_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock_file = tmp_path / "engine.lock.toml"
    lock_file.write_text(
        '[libraries]\nolca-ipc = "2.7.0"\nolca-schema = "2.7.0"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(openlca_ipc, "LOCK_PATH", lock_file)
    monkeypatch.setattr(openlca_ipc, "version", lambda package: "2.7.0")

    openlca_ipc.check_library_versions()


def test_library_version_mismatch_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock_file = tmp_path / "engine.lock.toml"
    lock_file.write_text(
        '[libraries]\nolca-ipc = "2.7.0"\nolca-schema = "2.7.0"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(openlca_ipc, "LOCK_PATH", lock_file)
    monkeypatch.setattr(
        openlca_ipc,
        "version",
        lambda package: "2.8.0" if package == "olca-ipc" else "2.7.0",
    )

    with pytest.raises(RuntimeError, match="olca-ipc version mismatch"):
        openlca_ipc.check_library_versions()


def test_timeout_session_applies_default_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_request(self: requests.Session, *args: Any, **kwargs: Any) -> requests.Response:
        captured.update(kwargs)
        return requests.Response()

    monkeypatch.setattr(requests.Session, "request", fake_request)

    session = openlca_ipc.TimeoutSession(timeout_s=10)
    session.request("POST", "http://localhost:8080")

    assert captured["timeout"] == 10


def test_timeout_session_preserves_explicit_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_request(self: requests.Session, *args: Any, **kwargs: Any) -> requests.Response:
        captured.update(kwargs)
        return requests.Response()

    monkeypatch.setattr(requests.Session, "request", fake_request)

    session = openlca_ipc.TimeoutSession(timeout_s=10)
    session.request("POST", "http://localhost:8080", timeout=3)

    assert captured["timeout"] == 3


def test_engine_rejects_invalid_timeout() -> None:
    with pytest.raises(ValueError, match="timeout_s"):
        openlca_ipc.OpenLcaEngine("http://localhost:8080", timeout_s=0)


def test_engine_rejects_negative_retries() -> None:
    with pytest.raises(ValueError, match="retries"):
        openlca_ipc.OpenLcaEngine("http://localhost:8080", retries=-1)


def test_engine_rejects_more_than_one_retry() -> None:
    with pytest.raises(ValueError, match="one connection retry"):
        openlca_ipc.OpenLcaEngine("http://localhost:8080", retries=2)


def test_client_uses_timeout_and_retry_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(openlca_ipc, "check_library_versions", lambda: None)

    engine = openlca_ipc.OpenLcaEngine(
        "http://localhost:8080",
        timeout_s=15,
        retries=1,
        server_version="2.7.1",
    )
    client = engine.client()

    assert client.url == "http://localhost:8080"
    assert isinstance(client._s, openlca_ipc.TimeoutSession)
    assert client._s.timeout_s == 15

    adapter = cast(HTTPAdapter, client._s.get_adapter("http://"))
    retry = adapter.max_retries

    assert retry.total == 1
    assert retry.connect == 1
    assert retry.read == 0
    assert retry.status == 0


def test_server_version_guard_requires_attestation() -> None:
    with pytest.raises(RuntimeError, match="not verified"):
        openlca_ipc.check_server_version(None)
    assert openlca_ipc.check_server_version("2.7.1") == "2.7.1"
    with pytest.raises(RuntimeError, match="version mismatch"):
        openlca_ipc.check_server_version("2.7")


def test_calculate_returns_ready_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = object()

    class FakeResult:
        error = None

        def __init__(self) -> None:
            self.disposed = False

        def get_state(self) -> SimpleNamespace:
            return SimpleNamespace(is_ready=True, error=None)

        def dispose(self) -> None:
            self.disposed = True

    class FakeClient:
        def __init__(self) -> None:
            self.result = FakeResult()

        def calculate(self, received_setup: Any) -> FakeResult:
            assert received_setup is setup
            return self.result

    client = FakeClient()
    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")

    result = engine.calculate(client, setup)

    assert result is client.result
    assert result.disposed is False


def test_calculate_disposes_result_on_initial_error() -> None:
    setup = object()

    class FakeResult:
        error = "Calculation could not start"

        def __init__(self) -> None:
            self.disposed = False

        def dispose(self) -> None:
            self.disposed = True

    class FakeClient:
        def __init__(self) -> None:
            self.result = FakeResult()

        def calculate(self, received_setup: Any) -> FakeResult:
            assert received_setup is setup
            return self.result

    client = FakeClient()
    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")

    with pytest.raises(RuntimeError, match="Calculation could not start"):
        engine.calculate(client, setup)

    assert client.result.disposed is True


def test_calculate_disposes_result_on_state_error() -> None:
    setup = object()

    class FakeResult:
        error = None

        def __init__(self) -> None:
            self.disposed = False

        def get_state(self) -> SimpleNamespace:
            return SimpleNamespace(
                is_ready=False,
                error="Calculation failed",
            )

        def dispose(self) -> None:
            self.disposed = True

    class FakeClient:
        def __init__(self) -> None:
            self.result = FakeResult()

        def calculate(self, received_setup: Any) -> FakeResult:
            assert received_setup is setup
            return self.result

    client = FakeClient()
    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")

    with pytest.raises(RuntimeError, match="Calculation failed"):
        engine.calculate(client, setup)

    assert client.result.disposed is True


def test_calculate_classifies_transport_failure_as_engine_unavailable() -> None:
    class FailedClient:
        def calculate(self, setup: Any) -> Any:
            raise requests.ConnectionError("connection refused")

    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")
    with pytest.raises(openlca_ipc.EngineUnavailable, match="connection refused"):
        engine.calculate(FailedClient(), object())


def test_calculate_disposes_result_on_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = object()

    class FakeResult:
        error = None

        def __init__(self) -> None:
            self.disposed = False

        def get_state(self) -> SimpleNamespace:
            return SimpleNamespace(is_ready=False, error=None)

        def dispose(self) -> None:
            self.disposed = True

    class FakeClient:
        def __init__(self) -> None:
            self.result = FakeResult()

        def calculate(self, received_setup: Any) -> FakeResult:
            assert received_setup is setup
            return self.result

    clock = iter([0.0, 2.0])
    monkeypatch.setattr(time, "monotonic", lambda: next(clock))

    client = FakeClient()
    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")

    with pytest.raises(TimeoutError, match="did not finish"):
        engine.calculate(client, setup, timeout_s=1)

    assert client.result.disposed is True


def test_calculate_preserves_original_error_if_disposal_fails() -> None:
    setup = object()

    class FakeResult:
        error = "Original calculation error"

        def dispose(self) -> None:
            raise OSError("Disposal failed")

    class FakeClient:
        def calculate(self, received_setup: Any) -> FakeResult:
            assert received_setup is setup
            return FakeResult()

    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")

    with pytest.raises(RuntimeError, match="Original calculation error"):
        engine.calculate(FakeClient(), setup)


def test_ping_returns_true_for_valid_rpc_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeClient:
        def rpc_call(self, method: str, params: dict[str, str]) -> tuple[list[Any], None]:
            assert method == "data/get/descriptors"
            assert params == {"@type": "Process"}
            return [], None

    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")
    monkeypatch.setattr(engine, "client", lambda: FakeClient())

    assert engine.ping() is True


def test_ping_returns_false_for_rpc_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeClient:
        def rpc_call(self, method: str, params: dict[str, str]) -> tuple[None, str]:
            return None, "RPC error"

    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")
    monkeypatch.setattr(engine, "client", lambda: FakeClient())

    assert engine.ping() is False


def test_ping_returns_false_for_invalid_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeClient:
        def rpc_call(self, method: str, params: dict[str, str]) -> tuple[dict[str, Any], None]:
            return {}, None

    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")
    monkeypatch.setattr(engine, "client", lambda: FakeClient())

    assert engine.ping() is False


def test_ping_returns_false_for_connection_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = openlca_ipc.OpenLcaEngine("http://localhost:8080")

    def fail() -> Any:
        raise requests.ConnectionError("server unavailable")

    monkeypatch.setattr(engine, "client", fail)

    assert engine.ping() is False
