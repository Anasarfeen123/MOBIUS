"""openLCA IPC adapter (ADR 0001). Owner: Track 2.

Uses the official olca-ipc client with timeout-aware HTTP transport.
Python library versions are checked against engine.lock.toml.
"""

import time
import tomllib
from contextlib import suppress
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

LOCK_PATH = Path(__file__).resolve().parents[2] / "engine.lock.toml"


class EngineUnavailable(RuntimeError):
    """The IPC transport or server is unavailable."""


class EngineTimeout(TimeoutError):
    """The IPC operation exceeded its configured deadline."""


class EngineCalculationFailure(RuntimeError):
    """openLCA rejected or failed a calculation."""


def check_library_versions() -> None:
    """Refuse to initialize the engine when installed libraries differ from the lock."""
    with LOCK_PATH.open("rb") as lock_file:
        lock = tomllib.load(lock_file)

    for package in ("olca-ipc", "olca-schema"):
        expected = lock["libraries"][package]

        try:
            installed = version(package)
        except PackageNotFoundError as exc:
            raise RuntimeError(f"Required engine package {package} is not installed") from exc

        if installed != expected:
            raise RuntimeError(
                f"{package} version mismatch: expected {expected}, found {installed}"
            )


def check_server_version(actual: str | None) -> str:
    """Require an operator-verified Desktop version matching the engine lock."""
    with LOCK_PATH.open("rb") as lock_file:
        expected = str(tomllib.load(lock_file)["engine"]["openlca"])
    if not actual or not actual.strip():
        raise RuntimeError(
            "openLCA Desktop version is not verified; set MOBIUS_OPENLCA_SERVER_VERSION "
            "after checking the running Desktop version."
        )
    if actual.strip() != expected:
        raise RuntimeError(
            f"openLCA Desktop version mismatch: expected {expected}, found {actual.strip()}."
        )
    return expected


class TimeoutSession(requests.Session):
    def __init__(self, timeout_s: float) -> None:
        super().__init__()
        self.timeout_s = timeout_s

    def request(self, *args: Any, **kwargs: Any) -> requests.Response:
        kwargs.setdefault("timeout", self.timeout_s)
        return super().request(*args, **kwargs)


class OpenLcaEngine:
    kind = "openlca-ipc"

    def __init__(
        self,
        url: str,
        timeout_s: float = 120.0,
        retries: int = 1,
        server_version: str | None = None,
    ) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be greater than zero")
        if retries not in {0, 1}:
            raise ValueError("retries must be zero or one; only one connection retry is supported")

        self.url = url.rstrip("/")
        self.timeout_s = timeout_s
        self.retries = retries
        self.server_version = server_version

    def client(self) -> Any:
        """Return a timeout-aware official olca_ipc client."""
        check_library_versions()
        check_server_version(self.server_version)

        import olca_ipc

        retry_policy = Retry(
            total=self.retries,
            connect=self.retries,
            read=0,
            redirect=0,
            status=0,
            allowed_methods=frozenset({"POST"}),
            backoff_factor=0.2,
        )

        session = TimeoutSession(self.timeout_s)
        session.mount("http://", HTTPAdapter(max_retries=retry_policy))
        session.mount("https://", HTTPAdapter(max_retries=retry_policy))

        client = olca_ipc.Client(self.url)
        client._s = session

        return client

    def calculate(
        self,
        client: Any,
        setup: Any,
        timeout_s: float | None = None,
        poll_interval_s: float = 0.5,
    ) -> Any:
        """Run an openLCA calculation and wait for completion.

        Returns the ready olca_ipc.Result handle. The caller is responsible
        for disposing of the result after retrieving its data.

        The timeout bounds the readiness polling period. Individual IPC
        requests remain subject to the HTTP timeout configured on the client.
        """
        wait_timeout = self.timeout_s if timeout_s is None else timeout_s

        if wait_timeout <= 0:
            raise ValueError("timeout_s must be greater than zero")
        if poll_interval_s <= 0:
            raise ValueError("poll_interval_s must be greater than zero")

        deadline = time.monotonic() + wait_timeout
        session = getattr(client, "_s", None)
        if isinstance(session, TimeoutSession):
            session.timeout_s = min(self.timeout_s, wait_timeout)
        try:
            result = client.calculate(setup)
        except requests.Timeout as exc:
            raise EngineTimeout("openLCA IPC request timed out while starting calculation") from exc
        except requests.RequestException as exc:
            raise EngineUnavailable(f"openLCA IPC request failed: {exc}") from exc

        try:
            if result.error is not None:
                raise EngineCalculationFailure(f"openLCA calculation failed: {result.error}")

            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise EngineTimeout(
                        f"openLCA calculation did not finish within {wait_timeout} seconds"
                    )
                session = getattr(client, "_s", None)
                if isinstance(session, TimeoutSession):
                    session.timeout_s = min(self.timeout_s, remaining)
                try:
                    state = result.get_state()
                except requests.Timeout as exc:
                    raise EngineTimeout("openLCA IPC request timed out while polling") from exc
                except requests.RequestException as exc:
                    raise EngineUnavailable(f"openLCA IPC request failed: {exc}") from exc

                if state is None:
                    raise EngineCalculationFailure("openLCA returned no calculation state")

                if state.error:
                    raise EngineCalculationFailure(f"openLCA calculation failed: {state.error}")

                if state.is_ready:
                    return result

                if remaining <= 0:
                    raise EngineTimeout(
                        f"openLCA calculation did not finish within {wait_timeout} seconds"
                    )

                time.sleep(min(poll_interval_s, remaining))

        except Exception:
            with suppress(Exception):
                result.dispose()
            raise

    @staticmethod
    def close(client: Any) -> None:
        """Close the HTTP session owned by an IPC client."""
        session = getattr(client, "_s", None)
        if session is not None:
            session.close()

    def ping(self) -> bool:
        """Check IPC availability using a read-only JSON-RPC request."""
        try:
            client = self.client()
            try:
                result, error = client.rpc_call(
                    "data/get/descriptors",
                    {"@type": "Process"},
                )
                return error is None and isinstance(result, list)
            finally:
                self.close(client)
        except (requests.RequestException, OSError, TimeoutError, ValueError, RuntimeError):
            return False
