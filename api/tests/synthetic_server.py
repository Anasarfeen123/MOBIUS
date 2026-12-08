"""Local browser-test server. Never use with a production database."""

import os

import uvicorn
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.engine_adapter import SyntheticMatrixAdapter
from app.execution import ExecutionService
from app.main import create_app
from tests.synthetic_fixture import seed_synthetic


def main() -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    os.environ["MOBIUS_DATABASE_URL"] = url
    get_settings.cache_clear()
    engine = create_engine(url)
    with engine.begin() as db:
        _, bev, petrol = seed_synthetic(db, "synthetic-browser-v1")
        db.execute(
            text(
                "UPDATE mobius.vehicle_variant SET model = 'Browser reference SUV' "
                "WHERE id IN (:bev, :petrol)"
            ),
            {"bev": bev, "petrol": petrol},
        )
    app = create_app(ExecutionService(engine, SyntheticMatrixAdapter(), timeout_s=10))
    port = int(os.environ.get("MOBIUS_TEST_API_PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")


if __name__ == "__main__":
    main()
