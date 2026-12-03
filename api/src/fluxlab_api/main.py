"""Application factory.

Rules that keep the API hostable later: the server holds no state that
cannot be rebuilt from a scene document; every request carries its scene;
the browser reaches the engine only through these routes.

The one exception is a running job (`fluxlab_api.jobs`): a layout search
takes minutes, so the server keeps it, with its progress and its result,
until the client has fetched them. The request that started the job carried
everything it needs, and nothing else depends on it.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic.json_schema import models_json_schema

import fluxlab_api
from fluxlab_api import schema as S
from fluxlab_api.cache import make_basis_cache, make_table_cache
from fluxlab_api.convert import SceneError
from fluxlab_api.jobs import JobRegistry
from fluxlab_api.routes import compute, hold, jobs, maps, meta, scene, winding


def default_web_dist() -> Path | None:
    """Built web UI to serve: $FLUXLAB_WEB_DIST, else web/dist of a source checkout."""
    env = os.environ.get("FLUXLAB_WEB_DIST")
    candidates = [Path(env)] if env else []
    candidates.append(Path(__file__).resolve().parents[3] / "web" / "dist")
    for path in candidates:
        if (path / "index.html").is_file():
            return path
    return None


def default_optimise_workers() -> int:
    """Processes a layout search evaluates layouts in: $FLUXLAB_OPTIMISE_WORKERS,
    else one per processor up to eight. 0 runs the search in the server process."""
    env = os.environ.get("FLUXLAB_OPTIMISE_WORKERS")
    if env is not None:
        try:
            return max(int(env), 0)
        except ValueError:
            raise ValueError(f"FLUXLAB_OPTIMISE_WORKERS must be a whole number, not {env!r}") from None
    return min(os.cpu_count() or 1, 8)


def create_app(web_dist: Path | None = None, serve_web: bool = True, optimise_workers: int | None = None) -> FastAPI:
    """Build the app. With `serve_web`, the built UI at `web_dist` (or the
    default location) is served at `/` next to the API. `optimise_workers`
    is the number of processes of a layout search (default:
    `default_optimise_workers`)."""
    registry = JobRegistry()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        registry.cancel_all()

    app = FastAPI(
        lifespan=lifespan,
        title="FluxLab API",
        version=fluxlab_api.__version__,
        description="Local API over the FluxLab EM engine. All quantities SI; keys carry unit suffixes.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.basis_cache = make_basis_cache()
    app.state.table_cache = make_table_cache()
    app.state.jobs = registry
    app.state.optimise_workers = default_optimise_workers() if optimise_workers is None else optimise_workers

    @app.exception_handler(SceneError)
    def scene_error(_: Request, exc: SceneError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    app.include_router(meta.router)
    app.include_router(scene.router)
    app.include_router(compute.router)
    app.include_router(hold.router)
    app.include_router(maps.router)
    app.include_router(jobs.router)
    app.include_router(winding.router)

    def openapi() -> dict:
        if app.openapi_schema is None:
            doc = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
            # The slice, arrow, force-arrow, field-line and hold-map routes return binary
            # frames; publish their JSON header schemas so clients can generate types for them.
            headers = (S.SliceHeader, S.ArrowsHeader, S.ForceArrowsHeader, S.FieldLinesHeader, S.HoldMapHeader)
            _, extra = models_json_schema([(header, "serialization") for header in headers],
                                          ref_template="#/components/schemas/{model}")
            for name, definition in extra.get("$defs", {}).items():
                doc["components"]["schemas"].setdefault(name, definition)
            app.openapi_schema = doc
        return app.openapi_schema

    app.openapi = openapi

    if serve_web and web_dist is None:
        web_dist = default_web_dist()
    if serve_web and web_dist is not None:
        app.mount("/", StaticFiles(directory=web_dist, html=True), name="web")
    else:
        @app.get("/", include_in_schema=False)
        def no_ui() -> JSONResponse:
            return JSONResponse({
                "detail": "FluxLab API is running, but no built web UI was found. Build it with "
                          "`pnpm --dir web build`, or run the dev server with `pnpm --dir web dev`.",
                "api_docs": "/api/docs",
            })
    return app
