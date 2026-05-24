"""Dead Letter Queue — preserves failed ingestion payloads."""

from services.dlq.service import record_dlq_entry, list_dlq_entries, resolve_dlq_entry

__all__ = [
    "record_dlq_entry",
    "list_dlq_entries",
    "resolve_dlq_entry",
]
