"""Only model-consumed and display-permitted ranges reach the parameter editor."""

from app.routers.catalog import effective_override_ranges


def test_effective_override_ranges_respects_consumption_and_rights() -> None:
    definition = {
        "unit": "km/L",
        "base": 25,
        "low": 20,
        "high": 30,
        "source_id": "source",
        "source_permissions": {"store": True, "transform": True, "display": True},
    }
    snapshot = {
        "applicable_parameter_codes": ["fe_test", "restricted", "unresolved"],
        "parameter_defs": {
            "fe_test": definition,
            "unused": definition,
            "restricted": {
                **definition,
                "source_permissions": {"store": True, "transform": True, "display": False},
            },
        },
    }
    assert effective_override_ranges(snapshot) == [
        {
            "code": "fe_test",
            "unit": "km/L",
            "base": 25,
            "low": 20,
            "high": 30,
            "source_id": "source",
        }
    ]
