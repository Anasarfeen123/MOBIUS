"""Engine selection. MOBIUS_ENGINE=numpy switches to the labelled fallback."""

from app.config import Settings
from app.engine.numpy_solver import NumpyEngine
from app.engine.openlca_ipc import OpenLcaEngine


def get_engine(settings: Settings) -> NumpyEngine | OpenLcaEngine:
    if settings.engine == "numpy":
        return NumpyEngine()
    return OpenLcaEngine(
        settings.openlca_url,
        settings.engine_timeout_s,
        settings.engine_retries,
        settings.openlca_server_version,
    )
