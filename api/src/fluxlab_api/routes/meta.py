from __future__ import annotations

import numpy as np
from fastapi import APIRouter

import fluxlab_api
import fluxlab_engine
from fluxlab_api import schema as S
from fluxlab_api.convert import heat_from_engine, target_from_engine
from fluxlab_engine import (
    AWG_GAUGES,
    COPPER_DENSITY,
    COPPER_RESISTIVITY_20C,
    COPPER_TEMPERATURE_COEFFICIENT,
    DEFAULT_GRAVITY,
    DEFAULT_RESERVE_REQUIREMENT,
    NOMINAL_COIL_VOLTAGE,
    HeatModel,
    HoldLimits,
    MagneticSphere,
)
from fluxlab_engine import assumptions as A
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/health")
def health() -> S.Health:
    return S.Health(status="ok", api_version=fluxlab_api.__version__, engine_version=fluxlab_engine.__version__,
                    backend=DEFAULT_BACKEND.name, schema_version=S.SCHEMA_VERSION)


@router.get("/model")
def model() -> S.ModelInfo:
    """Assumptions and statements behind field values, forces on the ball, holds, maps, layout searches, windings,
    guided designs and the Control view."""
    return S.ModelInfo(
        assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                     for a in A.ASSUMPTIONS],
        result_statement=A.RESULT_STATEMENT,
        target_assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                            for a in A.TARGET_ASSUMPTIONS],
        force_statement=A.FORCE_STATEMENT,
        gravity_m_s2=DEFAULT_GRAVITY,
        default_target=target_from_engine(MagneticSphere("Ball", np.zeros(3))),
        accuracy_target=A.ACCURACY_TARGET,
        reduced_accuracy_fraction=A.reduced_accuracy_fraction(),
        quadrature=S.QuadratureInfo(tolerance=DEFAULT_DISCRETIZATION.tolerance,
                                    max_order=DEFAULT_DISCRETIZATION.max_order),
        field_line_accuracy_target=A.FIELD_LINE_ACCURACY_TARGET,
        hold_assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                          for a in A.HOLD_ASSUMPTIONS],
        hold_statement=A.HOLD_STATEMENT,
        default_hold_limits=S.HoldLimits(max_current_A=HoldLimits().max_current, min_field_T=HoldLimits().min_field),
        copper_resistivity_ohm_m=COPPER_RESISTIVITY_20C,
        map_assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                         for a in A.MAP_ASSUMPTIONS],
        map_statement=A.MAP_STATEMENT,
        default_reserve_requirement=DEFAULT_RESERVE_REQUIREMENT,
        search_assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                            for a in A.SEARCH_ASSUMPTIONS],
        search_statement=A.SEARCH_STATEMENT,
        winding_assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                             for a in A.WINDING_ASSUMPTIONS],
        winding_statement=A.WINDING_STATEMENT,
        guided_assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                            for a in A.GUIDED_ASSUMPTIONS],
        guided_statement=A.GUIDED_STATEMENT,
        control_assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                             for a in A.CONTROL_ASSUMPTIONS],
        control_statement=A.CONTROL_STATEMENT,
        nominal_coil_voltage_V=NOMINAL_COIL_VOLTAGE,
        default_heat=heat_from_engine(HeatModel()),
        copper_temperature_coefficient_per_K=COPPER_TEMPERATURE_COEFFICIENT,
        copper_density_kg_m3=COPPER_DENSITY,
        awg_gauges=list(AWG_GAUGES),
    )
