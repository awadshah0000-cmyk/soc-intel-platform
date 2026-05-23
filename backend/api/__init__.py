from api.routes.ingest import router as ingest_router
from api.routes.investigation import router as investigation_router
from api.routes.decisions import router as decision_router
from api.routes.entities import router as entity_router

__all__ = [
    "ingest_router",
    "investigation_router",
    "decision_router",
    "entity_router",
]
