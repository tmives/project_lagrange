from __future__ import annotations

from fastapi import APIRouter

import fluxlab_api
import fluxlab_engine
from fluxlab_api import schema as S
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
    """Assumptions and accuracy statement behind every field value."""
    return S.ModelInfo(
        assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                     for a in A.ASSUMPTIONS],
        result_statement=A.RESULT_STATEMENT,
        accuracy_target=A.ACCURACY_TARGET,
        reduced_accuracy_fraction=A.reduced_accuracy_fraction(),
        quadrature=S.QuadratureInfo(tolerance=DEFAULT_DISCRETIZATION.tolerance,
                                    max_order=DEFAULT_DISCRETIZATION.max_order),
        field_line_accuracy_target=A.FIELD_LINE_ACCURACY_TARGET,
    )
