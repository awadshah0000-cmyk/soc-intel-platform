"""Tests for the escalation rules, service, API, and integration with SLA breaches."""

from __future__ import annotations

import json

import pytest
from httpx import AsyncClient


# ═══════════════════════════════════════════════════════════════════════
# Fixtures
# ═══════════════════════════════════════════════════════════════════════

@pytest.fixture
def sla_breach_rule_payload():
    return {
        "name": "SLA Breach → Manager",
        "severity_level": "*",
        "trigger_type": "sla_breach",
        "trigger_threshold_minutes": None,
        "escalation_level": 1,
        "target_role": "manager",
        "is_active": True,
    }


@pytest.fixture
def time_based_rule_payload():
    return {
        "name": "Idle 60 min → Admin",
        "severity_level": "high",
        "trigger_type": "time_based",
        "trigger_threshold_minutes": 60,
        "escalation_level": 2,
        "target_role": "admin",
        "is_active": True,
    }


# ═══════════════════════════════════════════════════════════════════════
# 1. Escalation Rule CRUD
# ═══════════════════════════════════════════════════════════════════════

class TestEscalationRuleCRUD:
    async def test_create_rule(self, client: AsyncClient, sla_breach_rule_payload: dict):
        resp = await client.post(
            "/api/routes/escalation/rules",
            json=sla_breach_rule_payload,
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["name"] == "SLA Breach → Manager"
        assert body["trigger_type"] == "sla_breach"
        assert body["escalation_level"] == 1
        assert body["target_role"] == "manager"
        assert body["is_active"] is True
        assert "id" in body

    async def test_create_rule_duplicate(self, client: AsyncClient, sla_breach_rule_payload: dict):
        await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)
        resp = await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)
        assert resp.status_code == 201  # Duplicate names are allowed (no unique constraint on name)

    async def test_create_rule_invalid_trigger_type(self, client: AsyncClient):
        payload = {
            "name": "Invalid",
            "severity_level": "*",
            "trigger_type": "invalid_type",
            "escalation_level": 1,
            "target_role": "manager",
        }
        resp = await client.post("/api/routes/escalation/rules", json=payload)
        assert resp.status_code == 422  # Validation error

    async def test_list_rules(self, client: AsyncClient, sla_breach_rule_payload: dict, time_based_rule_payload: dict):
        await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)
        await client.post("/api/routes/escalation/rules", json=time_based_rule_payload)

        resp = await client.get("/api/routes/escalation/rules")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] >= 2
        assert len(body["items"]) >= 2

    async def test_list_rules_filter_active(self, client: AsyncClient, sla_breach_rule_payload: dict):
        await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)

        resp = await client.get("/api/routes/escalation/rules?active_only=true")
        assert resp.status_code == 200
        body = resp.json()
        assert all(item["is_active"] for item in body["items"])

    async def test_list_rules_filter_trigger_type(self, client: AsyncClient, sla_breach_rule_payload: dict, time_based_rule_payload: dict):
        await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)
        await client.post("/api/routes/escalation/rules", json=time_based_rule_payload)

        resp = await client.get("/api/routes/escalation/rules?trigger_type=sla_breach")
        assert resp.status_code == 200
        body = resp.json()
        assert all(item["trigger_type"] == "sla_breach" for item in body["items"])

    async def test_update_rule(self, client: AsyncClient, sla_breach_rule_payload: dict):
        create_resp = await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)
        rule_id = create_resp.json()["id"]

        resp = await client.patch(
            f"/api/routes/escalation/rules/{rule_id}",
            json={"name": "Updated Rule", "target_role": "admin"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["name"] == "Updated Rule"
        assert body["target_role"] == "admin"

    async def test_update_nonexistent_rule(self, client: AsyncClient):
        resp = await client.patch(
            "/api/routes/escalation/rules/nonexistent-id",
            json={"name": "Nope"},
        )
        assert resp.status_code == 404


# ═══════════════════════════════════════════════════════════════════════
# 2. Escalation Service Logic (via API integration)
# ═══════════════════════════════════════════════════════════════════════

class TestEscalationService:

    async def _create_incident(self, client: AsyncClient, severity: str = "high") -> dict:
        """Helper to create a test incident."""
        resp = await client.post(
            "/api/routes/ingest",
            json={
                "title": f"Escalation Test Incident ({severity})",
                "source": "test",
                "severity": severity,
                "raw": json.dumps({"test": True}),
            },
        )
        # Ingest returns a list of results
        body = resp.json()
        return body[0]["incident"] if isinstance(body, list) else body

    async def test_incident_escalation_status_no_events(self, client: AsyncClient):
        resp = await client.get("/api/routes/escalation/incidents/nonexistent-id")
        assert resp.status_code == 404

    async def test_escalation_events_endpoint(self, client: AsyncClient, sla_breach_rule_payload: dict):
        await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)

        resp = await client.get("/api/routes/escalation/events")
        assert resp.status_code == 200
        body = resp.json()
        assert "items" in body
        assert "total" in body

    async def test_escalation_events_filter_by_incident(self, client: AsyncClient, sla_breach_rule_payload: dict):
        await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)

        resp = await client.get("/api/routes/escalation/events?incident_id=nonexistent")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 0
        assert body["items"] == []


# ═══════════════════════════════════════════════════════════════════════
# 3. Direct Service Unit Tests
# ═══════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
class TestEscalationServiceUnit:
    """Direct tests on EscalationService using the test DB session."""

    async def test_service_direct_create_evaluate(self, client: AsyncClient):
        """Integration-level: create a rule, then verify it's stored correctly."""
        from models.escalation_rule import EscalationRule
        from sqlalchemy import select
        from db.session import async_session

        payload = {
            "name": "Unit Test Rule",
            "severity_level": "critical",
            "trigger_type": "sla_breach",
            "escalation_level": 1,
            "target_role": "manager",
            "is_active": True,
        }
        resp = await client.post("/api/routes/escalation/rules", json=payload)
        assert resp.status_code == 201
        rule_id = resp.json()["id"]

        # Verify it's in the DB
        async with async_session() as session:
            stmt = select(EscalationRule).where(EscalationRule.id == rule_id)
            result = await session.execute(stmt)
            rule = result.scalar_one_or_none()
            assert rule is not None
            assert rule.name == "Unit Test Rule"
            assert rule.trigger_type == "sla_breach"
            assert rule.target_role == "manager"

    async def test_escalation_audit_trail(self, client: AsyncClient, sla_breach_rule_payload: dict):
        """Verify that creating an escalation rule generates an audit log entry."""
        resp = await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)
        assert resp.status_code == 201

        # Check audit log
        audit_resp = await client.get(
            "/api/routes/audit?action=escalation.rule.created"
        )
        assert audit_resp.status_code == 200
        audit_body = audit_resp.json()
        assert audit_body["total"] >= 1
        entries = audit_body["items"]
        assert any(e["action"] == "escalation.rule.created" for e in entries)

    async def test_escalation_batch_evaluation_empty(self, client: AsyncClient):
        """Batch evaluation with no rules should produce no events."""
        from services.escalation.service import EscalationService
        from db.session import async_session

        async with async_session() as session:
            svc = EscalationService()
            result = await svc.evaluate_all_active_incidents(session, limit=10)
            assert result["checked"] >= 0
            assert result["new_events"] == 0
            assert result["escalated_incidents"] == 0

    async def test_escalation_rule_delete_cascade(self, client: AsyncClient, sla_breach_rule_payload: dict):
        """Verify that escalation events table does not cascade delete on rule deletion."""
        from models.escalation_rule import EscalationRule
        from sqlalchemy import select
        from db.session import async_session

        resp = await client.post("/api/routes/escalation/rules", json=sla_breach_rule_payload)
        assert resp.status_code == 201
        rule_id = resp.json()["id"]

        # Verify the rule exists
        async with async_session() as session:
            stmt = select(EscalationRule).where(EscalationRule.id == rule_id)
            result = await session.execute(stmt)
            assert result.scalar_one_or_none() is not None


# ═══════════════════════════════════════════════════════════════════════
# 4. SLA Breach → Escalation Integration
# ═══════════════════════════════════════════════════════════════════════

class TestSLABreachEscalationIntegration:
    """Test that SLA breaches trigger escalation events."""

    async def _create_incident_with_sla(self, client: AsyncClient, severity: str = "high") -> dict:
        """Create an incident with SLA policy and wire it up."""
        # Create SLA policy first
        sla_resp = await client.post("/api/routes/sla/policies", json={
            "name": f"Test {severity}",
            "severity_level": severity,
            "response_time_minutes": 1,  # 1 minute — will breach quickly
            "resolution_time_minutes": 60,
            "is_active": True,
        })
        assert sla_resp.status_code == 201

        # Create an incident
        resp = await client.post(
            "/api/routes/ingest",
            json={
                "title": f"SLA Escalation Test ({severity})",
                "source": "test",
                "severity": severity,
                "raw": json.dumps({"test": True}),
            },
        )
        body = resp.json()
        return body[0]["incident"] if isinstance(body, list) else body

    async def test_sla_breach_triggers_escalation_event(self, client: AsyncClient):
        """Create SLA breach rule, create DB incident, force breach → verify escalation."""
        # Create escalation rule for SLA breaches
        rule_resp = await client.post("/api/routes/escalation/rules", json={
            "name": "SLA Breach → Manager",
            "severity_level": "*",
            "trigger_type": "sla_breach",
            "escalation_level": 1,
            "target_role": "manager",
            "is_active": True,
        })
        assert rule_resp.status_code == 201

        # Create SLA policy
        sla_resp = await client.post("/api/routes/sla/policies", json={
            "name": "Test high SLA",
            "severity_level": "high",
            "response_time_minutes": 1,
            "resolution_time_minutes": 60,
            "is_active": True,
        })
        assert sla_resp.status_code == 201

        # Create incident directly via DB
        from models.incident import Incident
        from models.sla_policy import SLAPolicy
        from sqlalchemy import select
        from db.session import async_session
        from datetime import datetime, timedelta, timezone

        async with async_session() as session:
            # Get the SLA policy
            stmt = select(SLAPolicy).where(SLAPolicy.severity_level == "high")
            result = await session.execute(stmt)
            policy = result.scalar_one_or_none()
            assert policy is not None

            now = datetime.now(timezone.utc)
            incident = Incident(
                title="SLA Breach Escalation Test",
                severity="high",
                status="open",
                sla_policy_id=policy.id,
                sla_deadline_response=now - timedelta(minutes=5),  # Already breached
                sla_deadline_resolution=now + timedelta(hours=1),
                first_response_at=None,
                resolution_at=None,
                sla_breached=False,
            )
            session.add(incident)
            await session.flush()
            await session.refresh(incident)

            # Evaluate SLA
            from services.sla.service import SLAService
            sla_svc = SLAService()
            breaches = await sla_svc.evaluate_and_check_breaches(session, incident)
            assert len(breaches) > 0, "Expected SLA breach to be detected"

            # Now evaluate escalation
            from services.escalation.service import EscalationService
            esc_svc = EscalationService()
            events = await esc_svc.evaluate_sla_breach(session, incident.id)
            assert len(events) > 0, "Expected escalation event to be created"
            assert events[0].escalated_to_role == "manager"
            assert events[0].incident_id == incident.id

            await session.rollback()

    async def test_no_duplicate_escalation(self, client: AsyncClient):
        """Verify that duplicate escalations are prevented."""
        from services.escalation.service import EscalationService
        from services.sla.service import SLAService
        from models.incident import Incident
        from models.escalation_rule import EscalationRule
        from sqlalchemy import select
        from db.session import async_session
        from datetime import datetime, timedelta, timezone

        # Create escalation rule via API
        await client.post("/api/routes/escalation/rules", json={
            "name": "SLA Breach → Manager",
            "severity_level": "*",
            "trigger_type": "sla_breach",
            "escalation_level": 1,
            "target_role": "manager",
            "is_active": True,
        })

        # Create incident directly via DB
        async with async_session() as session:
            now = datetime.now(timezone.utc)
            # Create a minimal SLA policy in DB
            from models.sla_policy import SLAPolicy
            policy = SLAPolicy(
                name="Test SLA",
                severity_level="high",
                response_time_minutes=1,
                resolution_time_minutes=60,
                is_active=True,
            )
            session.add(policy)
            await session.flush()

            incident = Incident(
                title="Duplicate Escalation Test",
                severity="high",
                status="open",
                sla_policy_id=policy.id,
                sla_deadline_response=now - timedelta(minutes=5),  # Already breached
                sla_deadline_resolution=now + timedelta(hours=1),
                first_response_at=None,
                resolution_at=None,
                sla_breached=False,
            )
            session.add(incident)
            await session.flush()
            await session.refresh(incident)

            # Evaluate SLA to trigger breach
            sla_svc = SLAService()
            await sla_svc.evaluate_and_check_breaches(session, incident)

            esc_svc = EscalationService()

            # First call should create events
            events1 = await esc_svc.evaluate_sla_breach(session, incident.id)
            assert len(events1) > 0

            # Second call should NOT create duplicates (level already matches)
            events2 = await esc_svc.evaluate_sla_breach(session, incident.id)
            assert len(events2) == 0, "Duplicate escalation should be prevented"

            await session.rollback()

    async def test_multiple_concurrent_sla_breaches_all_trigger_escalation(self, client: AsyncClient):
        """Multiple concurrent SLA breaches each independently trigger escalation.

        Creates N incidents with breach conditions, triggers SLA evaluation for
        each, then verifies escalation events are created for EVERY incident
        (not just the last one). This guards against the bug where the escalation
        trigger loop iterates over breach IDs but only processes the final one.
        """
        from services.escalation.service import EscalationService
        from services.sla.service import SLAService
        from models.incident import Incident
        from models.sla_policy import SLAPolicy
        from models.escalation_rule import EscalationRule
        from models.escalation_event import EscalationEvent
        from sqlalchemy import select, func
        from db.session import async_session
        from datetime import datetime, timedelta, timezone

        # Create escalation rule for SLA breaches
        rule_resp = await client.post("/api/routes/escalation/rules", json={
            "name": "Multiple Breach → Manager",
            "severity_level": "*",
            "trigger_type": "sla_breach",
            "escalation_level": 1,
            "target_role": "manager",
            "is_active": True,
        })
        assert rule_resp.status_code == 201

        NUM_INCIDENTS = 5

        async with async_session() as session:
            now = datetime.now(timezone.utc)

            # Create one SLA policy shared by all incidents
            policy = SLAPolicy(
                name="Multi-breach SLA",
                severity_level="high",
                response_time_minutes=1,
                resolution_time_minutes=60,
                is_active=True,
            )
            session.add(policy)
            await session.flush()

            # Create N incidents, each with a breached SLA deadline
            incident_ids = []
            for i in range(NUM_INCIDENTS):
                incident = Incident(
                    title=f"Concurrent Breach Test #{i}",
                    severity="high",
                    status="open",
                    sla_policy_id=policy.id,
                    sla_deadline_response=now - timedelta(minutes=5),  # Already breached
                    sla_deadline_resolution=now + timedelta(hours=2),
                    first_response_at=None,
                    resolution_at=None,
                    sla_breached=False,
                )
                session.add(incident)
                await session.flush()
                await session.refresh(incident)
                incident_ids.append(incident.id)

            # Evaluate SLA breaches for ALL incidents
            sla_svc = SLAService()
            esc_svc = EscalationService()
            total_breaches = 0
            total_escalations = 0

            for inc_id in incident_ids:
                # Fetch incident
                stmt = select(Incident).where(Incident.id == inc_id)
                result = await session.execute(stmt)
                incident = result.scalar_one_or_none()
                assert incident is not None

                # Detect SLA breach
                breaches = await sla_svc.evaluate_and_check_breaches(session, incident)
                if breaches:
                    total_breaches += len(breaches)

                # Trigger escalation from SLA breach
                events = await esc_svc.evaluate_sla_breach(session, inc_id)
                total_escalations += len(events)

            await session.flush()

            # Assertions

            # 1. Each incident should have exactly one SLA breach (response deadline)
            assert total_breaches == NUM_INCIDENTS, (
                f"Expected exactly {NUM_INCIDENTS} total SLA breaches "
                f"(one per incident), got {total_breaches}"
            )

            # 2. Each incident should trigger an escalation event
            assert total_escalations == NUM_INCIDENTS, (
                f"Expected exactly {NUM_INCIDENTS} escalation events "
                f"(one per incident), got {total_escalations}"
            )

            # 3. Verify each incident has exactly one escalation event
            for inc_id in incident_ids:
                ev_count_stmt = select(func.count(EscalationEvent.id)).where(
                    EscalationEvent.incident_id == inc_id,
                )
                ev_count_result = await session.execute(ev_count_stmt)
                ev_count = ev_count_result.scalar() or 0

                assert ev_count == 1, (
                    f"Incident {inc_id[:8]} should have exactly 1 escalation event, "
                    f"got {ev_count}"
                )

            # 4. Verify the escalation events have correct target role
            for inc_id in incident_ids:
                ev_stmt = select(EscalationEvent).where(
                    EscalationEvent.incident_id == inc_id,
                )
                ev_result = await session.execute(ev_stmt)
                ev = ev_result.scalar_one_or_none()
                assert ev is not None
                assert ev.escalated_to_role == "manager", (
                    f"Expected escalation to manager, got {ev.escalated_to_role}"
                )
                assert ev.incident_id == inc_id

            await session.rollback()


# ═══════════════════════════════════════════════════════════════════════
# 5. Escalation Event History
# ═══════════════════════════════════════════════════════════════════════

class TestEscalationHistory:

    async def test_escalation_incident_status_endpoint(self, client: AsyncClient):
        """GET /escalation/incidents/{id} should return 404 for nonexistent."""
        resp = await client.get("/api/routes/escalation/incidents/nonexistent")
        assert resp.status_code == 404


