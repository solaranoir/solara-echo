"""Contract and OpenAPI tests for GET /api/v1/solaraecho/models (SE-MVP-S09)."""

from __future__ import annotations

from app.api.routes.solaraecho import ModelDiscoveryResponse, get_prediction_service
from app.main import create_app
from app.solaraecho import (
    FreeSpacePathLossModel,
    ModelCapabilities,
    ModelRegistry,
    PathLossResult,
    PredictionService,
    PropagationPathInput,
)
from tests.unit.solaraecho._asgi_client import ASGITestClient


class _SecondVersionFsplStub:
    """Minimal v0.2.0 stub to test multi-version discovery and default_only filtering."""

    def __init__(self) -> None:
        self._capabilities = ModelCapabilities(
            model_id="fspl",
            version="0.2.0",
            display_name="Free-Space Path Loss (v0.2.0)",
            summary="Alternate version stub for discovery tests.",
            category="analytical_physics",
            assumptions=("Ideal free-space propagation.",),
            limitations=("No terrain or skywave modeling.",),
        )

    @property
    def capabilities(self) -> ModelCapabilities:
        return self._capabilities

    def check_applicability(self, inputs: PropagationPathInput) -> tuple[str, ...]:
        return ()

    def predict_path_loss(self, inputs: PropagationPathInput) -> PathLossResult:
        return PathLossResult(
            model_id="fspl",
            model_version="0.2.0",
            path_loss_db=80.0,
            assumptions=self._capabilities.assumptions,
        )


class TestModelDiscoveryEndpoint:
    def test_lists_registered_models_with_parameters_versions_and_limitations(self) -> None:
        client = ASGITestClient(create_app())
        response = client.get("/api/v1/solaraecho/models")

        assert response.status_code == 200
        payload = ModelDiscoveryResponse.model_validate(response.json())
        assert payload.schema_version == "0.1"
        assert [(m.model_id, m.version) for m in payload.models] == [
            ("fspl", "0.1.0"),
            ("log_distance", "0.1.0"),
        ]

        fspl, log_distance = payload.models
        assert fspl.parameters == ()
        assert fspl.assumptions
        assert fspl.limitations
        assert fspl.is_empirically_calibrated is False
        assert fspl.supports_terrain is False
        assert fspl.supports_hf_skywave is False

        log_param_names = {spec.name for spec in log_distance.parameters}
        assert log_param_names == {
            "reference_distance_m",
            "reference_loss_db",
            "path_loss_exponent",
            "shadowing_std_db",
            "random_seed",
        }
        assert log_distance.supports_seeded_stochasticity is True
        assert log_distance.limitations
        assert all(metric.supported is False for metric in log_distance.unsupported_metrics)
        assert [provider.provider_id for provider in payload.terrain_providers] == [
            "fixture_flat_earth"
        ]
        assert payload.terrain_providers[0].provenance.source_kind == "deterministic_fixture"

    def test_default_only_query_filters_multi_version_registry(self) -> None:
        registry = ModelRegistry((FreeSpacePathLossModel(),))
        registry.register(_SecondVersionFsplStub(), set_default=False)
        app = create_app()
        app.dependency_overrides[get_prediction_service] = lambda: PredictionService(registry)
        client = ASGITestClient(app)

        all_versions = ModelDiscoveryResponse.model_validate(
            client.get("/api/v1/solaraecho/models").json()
        )
        assert [(m.model_id, m.version) for m in all_versions.models] == [
            ("fspl", "0.1.0"),
            ("fspl", "0.2.0"),
        ]

        defaults = ModelDiscoveryResponse.model_validate(
            client.get("/api/v1/solaraecho/models", params={"default_only": "true"}).json()
        )
        assert [(m.model_id, m.version) for m in defaults.models] == [("fspl", "0.1.0")]

    def test_invalid_boolean_query_returns_radio_atlas_validation_error(self) -> None:
        client = ASGITestClient(create_app())
        response = client.get("/api/v1/solaraecho/models", params={"default_only": "not-a-bool"})

        assert response.status_code == 422
        body = response.json()
        assert body["error"]["code"] == "validation_error"
        assert body["error"]["message"] == "Request validation failed"
        assert isinstance(body["error"]["details"], list)
        assert body["error"]["details"]

    def test_openapi_schema_documents_model_discovery_contract(self) -> None:
        client = ASGITestClient(create_app())
        response = client.get("/openapi.json")

        assert response.status_code == 200
        schema = response.json()
        assert schema["info"]["title"] == "SolaraEcho API"
        assert schema["info"]["version"] == "0.1.0"

        path_item = schema["paths"]["/api/v1/solaraecho/models"]
        get_op = path_item["get"]
        assert get_op["summary"]
        assert get_op["description"]
        assert "solaraecho" in get_op["tags"]

        ok_schema = get_op["responses"]["200"]["content"]["application/json"]["schema"]
        assert ok_schema["$ref"] == "#/components/schemas/ModelDiscoveryResponse"

        components = schema["components"]["schemas"]
        assert "ModelDiscoveryResponse" in components
        assert "ModelCapabilities" in components
        assert "ParameterSpec" in components
        assert "TerrainProviderMetadata" in components
        assert "UnsupportedMetric" in components
