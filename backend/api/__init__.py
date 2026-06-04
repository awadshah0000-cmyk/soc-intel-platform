from api.routes.auth import router as auth_router
from api.routes.audit import router as audit_router
from api.routes.decisions import router as decision_router
from api.routes.dlq import router as dlq_router
from api.routes.entities import router as entity_router
from api.routes.incidents import router as incident_router
from api.routes.ingest import router as ingest_router
from api.routes.investigation import router as investigation_router
from api.routes.realtime import router as realtime_router
from api.routes.search import router as search_router
from api.routes.attachments import router as attachment_router
from api.routes.comments import router as comment_router
from api.routes.timeline import router as timeline_router
from api.routes.activity import router as activity_router
from api.routes.notifications import router as notification_router
from api.routes.sla import router as sla_router
from api.routes.escalation import router as escalation_router
from api.routes.analytics import router as analytics_router
from api.routes.assignment import router as assignment_router
from api.routes.jira import router as jira_router
from api.routes.soar import router as soar_router

__all__ = [
    "activity_router",
    "analytics_router",
    "attachment_router",
    "auth_router",
    "audit_router",
    "comment_router",
    "decision_router",
    "dlq_router",
    "entity_router",
    "incident_router",
    "ingest_router",
    "investigation_router",
    "jira_router",
    "soar_router",
    "realtime_router",
    "search_router",
    "timeline_router",
    "notification_router",
    "sla_router",
    "escalation_router",
    "assignment_router",
]

