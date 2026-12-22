"""HTTP API 层（薄路由：只做校验、编排调用、序列化）。"""

from fastapi import APIRouter

from qualiquery.api import (
    routes_auth,
    routes_entity,
    routes_icp,
    routes_meta,
    routes_query,
    routes_quick,
)


def build_router() -> APIRouter:
    router = APIRouter()
    router.include_router(routes_auth.router)
    router.include_router(routes_meta.router)
    router.include_router(routes_quick.router)
    router.include_router(routes_entity.router)
    router.include_router(routes_icp.router)
    router.include_router(routes_query.router)
    return router
