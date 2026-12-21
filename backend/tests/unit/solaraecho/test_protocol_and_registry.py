"""Unit tests for PropagationModel protocol, capability metadata, and ModelRegistry (SE-MVP-S03)."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from app.solaraecho.errors import (
    DuplicateModelError,
    ModelApplicabilityError,
    ModelContractError,
    ModelRegistryError,
    ModelValidationError,
    UnknownModelError,
)
from app.solaraecho.protocol import (
    ApplicabilityRange,
    ModelCapabilities,
    ParameterSpec,
    PropagationModel,
    validate_path_loss_result,
)
from app.solaraecho.registry import ModelRegistry
from app.solaraecho.schemas import (
    GeographicCoordinates,
    PathLossResult,
    PropagationPathInput,
    ReceiverInput,
    TransmitterInput,
)


def _sample_inputs(
    *,
    frequency_hz: float = 146_520_000.0,
    distance_m: float = 5_000.0,
    model_parameters: dict[str, bool | int | float | str] | None = None,
) -> PropagationPathInput:
    return PropagationPathInput(
        transmitter=TransmitterInput(
            coordinates=GeographicCoordinates(latitude=45.5231, longitude=-122.6765),
            power_dbm=36.99,
        ),
        receiver=ReceiverInput(
            coordinates=GeographicCoordinates(latitude=45.5681, longitude=-122.6765),
        ),
        distance_m=distance_m,
        frequency_hz=frequency_hz,
        model_parameters=model_parameters or {},
    )


class _StubModel:
    """Minimal protocol-conforming stub for testing SE-MVP-S03 without physics scope expansion."""

    def __init__(
        self,
        *,
        model_id: str = "stub_model",
        version: str = "0.1.0",
        display_name: str = "Stub Analytical Model",
        applicability: ApplicabilityRange | None = None,
        returned_model_id: str | None = None,
        returned_version: str | None = None,
    ) -> None:
        self._capabilities = ModelCapabilities(
            model_id=model_id,
            version=version,
            display_name=display_name,
            summary="Test stub for protocol and registry verification.",
            category="analytical_physics",
            parameters=(
                ParameterSpec(
                    name="offset_db",
                    value_type="float",
                    unit="dB",
                    required=False,
                    default=0.0,
                    description="Optional constant offset for stub testing.",
                ),
            ),
            applicability=applicability
            or ApplicabilityRange(
                min_frequency_mhz=30.0,
                max_frequency_mhz=6_000.0,
                min_distance_m=1.0,
                max_distance_m=200_000.0,
            ),
            assumptions=("Synthetic stub model for contract tests only.",),
            limitations=("Not a physical propagation model.",),
        )
        self._returned_model_id = returned_model_id or model_id
        self._returned_version = returned_version or version

    @property
    def capabilities(self) -> ModelCapabilities:
        return self._capabilities

    def check_applicability(self, inputs: PropagationPathInput) -> tuple[str, ...]:
        self._capabilities.applicability.validate_inputs(
            model_id=self._capabilities.model_id,
            frequency_mhz=inputs.frequency_mhz,
            distance_m=inputs.distance_m,
        )
        offset = inputs.model_parameters.get("offset_db", 0.0)
        if isinstance(offset, bool) or not isinstance(offset, (int, float)):
            raise ModelValidationError(
                "offset_db must be numeric",
                details={"parameter": "offset_db"},
            )
        if inputs.distance_km > 100.0:
            return ("Path exceeds 100 km; Earth curvature is not modeled in this stub.",)
        return ()

    def predict_path_loss(self, inputs: PropagationPathInput) -> PathLossResult:
        warnings = self.check_applicability(inputs)
        offset = float(inputs.model_parameters.get("offset_db", 0.0))
        return PathLossResult(
            model_id=self._returned_model_id,
            model_version=self._returned_version,
            path_loss_db=80.0 + offset,
            parameters_used={"offset_db": offset},
            assumptions=self._capabilities.assumptions,
            warnings=warnings,
        )


class _IncompleteObject:
    """Deliberately omits predict_path_loss to verify protocol enforcement."""

    @property
    def capabilities(self) -> ModelCapabilities:
        return _StubModel().capabilities


class _BadCapabilitiesObject:
    """Satisfies method names but returns invalid capabilities."""

    @property
    def capabilities(self) -> object:
        return {"model_id": "broken"}

    def check_applicability(self, inputs: PropagationPathInput) -> tuple[str, ...]:
        return ()

    def predict_path_loss(self, inputs: PropagationPathInput) -> PathLossResult:
        return _StubModel().predict_path_loss(inputs)


class TestProtocolAndCapabilities:
    def test_structural_protocol_conformance(self) -> None:
        stub = _StubModel()
        assert isinstance(stub, PropagationModel)
        assert not isinstance(_IncompleteObject(), PropagationModel)

    def test_parameter_spec_validates_defaults_and_required_flag(self) -> None:
        with pytest.raises(ValidationError, match="both required and declare a default"):
            ParameterSpec(
                name="exponent",
                value_type="float",
                required=True,
                default=2.0,
                description="Path loss exponent.",
            )
        with pytest.raises(ValidationError, match="must be numeric"):
            ParameterSpec(
                name="exponent",
                value_type="float",
                default=True,
                description="Path loss exponent.",
            )
        with pytest.raises(ValidationError, match="must be an int"):
            ParameterSpec(
                name="random_seed",
                value_type="int",
                default=False,
                description="PRNG seed.",
            )
        with pytest.raises(ValidationError):
            ParameterSpec(
                name="exponent",
                value_type="float",
                default=math.nan,
                description="Path loss exponent.",
            )

    def test_capabilities_rejects_duplicate_parameter_names_and_empirical_claim(self) -> None:
        param = ParameterSpec(
            name="exponent",
            value_type="float",
            default=2.0,
            description="Path loss exponent.",
        )
        with pytest.raises(ValidationError, match="Duplicate parameter"):
            ModelCapabilities(
                model_id="log_distance",
                version="0.1.0",
                display_name="Log-Distance",
                summary="Baseline model.",
                category="empirical_baseline",
                parameters=(param, param),
                assumptions=("Explicit parameters only.",),
                limitations=("Unvalidated baseline.",),
            )
        with pytest.raises(ValidationError):
            ModelCapabilities.model_validate(
                {
                    "model_id": "log_distance",
                    "version": "0.1.0",
                    "display_name": "Log-Distance",
                    "summary": "Baseline model.",
                    "category": "empirical_baseline",
                    "is_empirically_calibrated": True,
                    "assumptions": ("Explicit parameters only.",),
                    "limitations": ("Unvalidated baseline.",),
                }
            )

    def test_applicability_bounds_ordering_and_enforcement(self) -> None:
        with pytest.raises(ValidationError, match="min_frequency_mhz"):
            ApplicabilityRange(min_frequency_mhz=500.0, max_frequency_mhz=100.0)
        with pytest.raises(ValidationError, match="min_distance_m"):
            ApplicabilityRange(min_distance_m=1_000.0, max_distance_m=100.0)

        stub = _StubModel()
        with pytest.raises(ModelApplicabilityError) as low_freq:
            stub.check_applicability(_sample_inputs(frequency_hz=14_000_000.0))
        assert low_freq.value.code == "model_not_applicable"
        assert low_freq.value.model_id == "stub_model"

        with pytest.raises(ModelApplicabilityError):
            stub.check_applicability(_sample_inputs(frequency_hz=10_000_000_000.0))
        with pytest.raises(ModelApplicabilityError):
            stub.check_applicability(_sample_inputs(distance_m=0.5))
        with pytest.raises(ModelApplicabilityError):
            stub.check_applicability(_sample_inputs(distance_m=300_000.0))

    def test_protocol_predict_and_contract_verification(self) -> None:
        stub = _StubModel()
        result = stub.predict_path_loss(
            _sample_inputs(distance_m=150_000.0, model_parameters={"offset_db": 5.0})
        )
        verified = validate_path_loss_result(stub, result)
        assert verified.path_loss_db == 85.0
        assert len(verified.warnings) == 1
        assert stub.capabilities.reference.model_id == "stub_model"

        bad_id_model = _StubModel(model_id="stub_a", returned_model_id="stub_b")
        with pytest.raises(ModelContractError) as id_err:
            validate_path_loss_result(
                bad_id_model, bad_id_model.predict_path_loss(_sample_inputs())
            )
        assert id_err.value.code == "model_contract_violation"

        bad_ver_model = _StubModel(model_id="stub_a", version="0.1.0", returned_version="0.2.0")
        with pytest.raises(ModelContractError) as ver_err:
            validate_path_loss_result(
                bad_ver_model, bad_ver_model.predict_path_loss(_sample_inputs())
            )
        assert ver_err.value.code == "model_contract_violation"

    def test_model_validation_error_for_invalid_parameters(self) -> None:
        stub = _StubModel()
        with pytest.raises(ModelValidationError) as exc_info:
            stub.predict_path_loss(_sample_inputs(model_parameters={"offset_db": "bad"}))
        assert exc_info.value.code == "invalid_model_parameters"


class TestModelRegistry:
    def test_register_resolve_and_version_defaults(self) -> None:
        v1 = _StubModel(model_id="fspl", version="0.1.0")
        v2 = _StubModel(model_id="fspl", version="0.2.0")
        registry = ModelRegistry()
        registry.register(v1)
        registry.register(v2)

        assert len(registry) == 2
        assert "fspl" in registry
        assert registry.has_model("fspl")
        assert registry.has_model("fspl", "0.2.0")
        assert not registry.has_model("fspl", "9.9.9")
        assert registry.default_version("fspl") == "0.1.0"
        assert registry.resolve("fspl") is v1
        assert registry.resolve("fspl", version="0.2.0") is v2

        v3 = _StubModel(model_id="fspl", version="0.3.0")
        registry.register(v3, set_default=True)
        assert registry.default_version("fspl") == "0.3.0"
        assert registry.resolve("fspl") is v3
        assert registry.get_capabilities("fspl").version == "0.3.0"

    def test_rejects_unknown_model_and_unknown_version(self) -> None:
        registry = ModelRegistry([_StubModel(model_id="fspl", version="0.1.0")])

        with pytest.raises(UnknownModelError) as unknown_id:
            registry.resolve("itu_p1812")
        assert unknown_id.value.code == "unknown_model"
        assert unknown_id.value.available_models == ("fspl",)

        with pytest.raises(UnknownModelError) as unknown_version:
            registry.resolve("fspl", version="9.0.0")
        assert unknown_version.value.code == "unknown_model"
        assert unknown_version.value.available_versions == ("0.1.0",)

        with pytest.raises(UnknownModelError):
            registry.list_versions("missing")
        with pytest.raises(UnknownModelError):
            registry.default_version("missing")

    def test_rejects_duplicate_registration_and_non_conforming_objects(self) -> None:
        registry = ModelRegistry()
        registry.register(_StubModel(model_id="fspl", version="0.1.0"))

        with pytest.raises(DuplicateModelError) as dup:
            registry.register(_StubModel(model_id="fspl", version="0.1.0"))
        assert dup.value.code == "duplicate_model"

        with pytest.raises(ModelRegistryError) as bad_proto:
            registry.register(_IncompleteObject())  # type: ignore[arg-type]
        assert bad_proto.value.code == "model_registry_error"

        with pytest.raises(ModelRegistryError) as bad_caps:
            registry.register(_BadCapabilitiesObject())  # type: ignore[arg-type]
        assert bad_caps.value.code == "model_registry_error"

    def test_registry_ordering_is_deterministic_independent_of_insertion_order(self) -> None:
        models = [
            _StubModel(model_id="log_distance", version="0.2.0"),
            _StubModel(model_id="fspl", version="0.1.0"),
            _StubModel(model_id="log_distance", version="0.1.0"),
            _StubModel(model_id="alpha_baseline", version="1.0.0"),
        ]
        forward = ModelRegistry(models)
        reverse = ModelRegistry(reversed(models))

        assert forward.list_model_ids() == ("alpha_baseline", "fspl", "log_distance")
        assert forward.list_model_ids() == reverse.list_model_ids()
        assert forward.list_versions("log_distance") == ("0.1.0", "0.2.0")
        assert forward.list_versions("log_distance") == reverse.list_versions("log_distance")

        expected_keys = [
            ("alpha_baseline", "1.0.0"),
            ("fspl", "0.1.0"),
            ("log_distance", "0.1.0"),
            ("log_distance", "0.2.0"),
        ]
        assert [(c.model_id, c.version) for c in forward.list_capabilities()] == expected_keys
        assert forward.list_capabilities() == reverse.list_capabilities()
        assert [c.model_id for c in forward.list_capabilities(default_only=True)] == [
            "alpha_baseline",
            "fspl",
            "log_distance",
        ]
