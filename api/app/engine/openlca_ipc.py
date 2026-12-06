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


class TimeoutSession(requests.Session):
    def __init__(self, timeout_s: float) -> None:
        super().__init__()
        self.timeout_s = timeout_s

    def request(self, *args: Any, **kwargs: Any) -> requests.Response:
        kwargs.setdefault("timeout", self.timeout_s)
        return super().request(*args, **kwargs)


class OpenLcaEngine:
    kind = "openlca-ipc"

    def __init__(self, url: str, timeout_s: float = 120.0, retries: int = 1) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be greater than zero")
        if retries < 0:
            raise ValueError("retries cannot be negative")

        self.url = url.rstrip("/")
        self.timeout_s = timeout_s
        self.retries = retries

    def client(self) -> Any:
        """Return a timeout-aware official olca_ipc client."""
        check_library_versions()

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

        result = client.calculate(setup)

        try:
            if result.error is not None:
                raise RuntimeError(f"openLCA calculation failed: {result.error}")

            deadline = time.monotonic() + wait_timeout

            while True:
                state = result.get_state()

                if state is None:
                    raise RuntimeError("openLCA returned no calculation state")

                if state.error:
                    raise RuntimeError(f"openLCA calculation failed: {state.error}")

                if state.is_ready:
                    return result

                remaining = deadline - time.monotonic()

                if remaining <= 0:
                    raise TimeoutError(
                        f"openLCA calculation did not finish within {wait_timeout} seconds"
                    )

                time.sleep(min(poll_interval_s, remaining))

        except Exception:
            with suppress(Exception):
                result.dispose()
            raise

    def ping(self) -> bool:
        """Check IPC availability using a read-only JSON-RPC request."""
        try:
            client = self.client()
            result, error = client.rpc_call(
                "data/get/descriptors",
                {"@type": "Process"},
            )
            return error is None and isinstance(result, list)
        except (requests.RequestException, OSError, TimeoutError, ValueError, RuntimeError):
            return False
