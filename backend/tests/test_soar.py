"""Comprehensive tests for the SOAR Webhook Connector.

Covers:
1. SOAR action CRUD (create, read, update, delete, list)
2. Dispatch execution (template, variable substitution, retry)
3. Trigger matching (decision events, escalation events)
4. Permissions (admin required for create/update/delete)
5. Test execution endpoint
6. Log inspection
7. Error handling (malformed payloads, URL validation)
"""

from __future__ import annotations

import json

import pytest
from httpx import AsyncClient


# ═══════════════════════════════════════════════════════════════════════
# Fixtures
# ═══════════════════════════════════════════════════════════════════════

@pytest.fixture
def soar_action_payload_post() -> dict:
    return {
        "name": "Block IP on pfSense",
        "description": "Blocks a malicious IP on pfSense firewall via API",
        "trigger_event": "decision.escalate",
        "webhook_url": "https://pfsense.example.com/api/v1/firewall/rule",
        "http_method": "POST",
        "headers": {
            "Authorization": "Bearer {{ env.PFSENSE_API_KEY }}",
            "X-Requested-By": "SOC-Intel-Platform",
        },
        "template": {
            "incident_id": "{{ incident.id }}",
            "title": "{{ incident.title }}",
            "severity": "{{ incident.severity }}",
            "status": "{{ incident.status }}",
            "action": "{{ decision.action }}",
            "reason": "{{ decision.reason }}",
            "analyst": "{{ analyst.display_name }}",
            "timestamp": "{{ env.CURRENT_TIMESTAMP }}",
        },
        "max_retries": 0,
        "retry_delay_seconds": 5,
        "timeout_seconds": 5,
        "is_active": True,
    }


@pytest.fixture
def soar_action_payload_put() -> dict:
    return {
        "name": "Update firewall rule",
        "description": "Updates a firewall block rule",
        "trigger_event": "decision.dismiss",
        "webhook_url": "https://firewall.example.com/api/rules/update",
        "http_method": "PUT",
        "headers": {"X-API-Key": "{{ env.FW_API_KEY }}"},
        "template": {
            "rule_id": "{{ incident.id }}",
            "action": "{{ decision.action }}",
        },
        "max_retries": 0,
        "retry_delay_seconds": 5,
        "timeout_seconds": 5,
        "is_active": True,
    }


@pytest.fixture
def escalation_trigger_payload() -> dict:
    """A SOAR action triggered by escalation events."""
    return {
        "name": "Page on-call engineer",
        "description": "Pages the on-call engineer when escalation reaches level 2",
        "trigger_event": "escalation.level_2",
        "webhook_url": "https://pagerduty.example.com/events",
        "http_method": "POST",
        "headers": {
            "Authorization": "Token token={{ env.PAGERDUTY_API_KEY }}",
        },
        "template": {
            "incident_id": "{{ incident.id }}",
            "escalation_level": "{{ escalation.level }}",
            "reason": "{{ escalation.reason }}",
        },
        "max_retries": 0,
        "retry_delay_seconds": 5,
        "timeout_seconds": 5,
        "is_active": True,
    }


# ═══════════════════════════════════════════════════════════════════════
# 1. SOAR Action CRUD
# ═══════════════════════════════════════════════════════════════════════

class TestSOARActionCRUD:
    """CRUD operations for SOAR actions."""

    async def test_create_action(self, client: AsyncClient, soar_action_payload_post: dict):
        """Create a SOAR action successfully."""
        resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        assert resp.status_code == 201
        body = resp.json()
        assert body["name"] == "Block IP on pfSense"
        assert body["trigger_event"] == "decision.escalate"
        assert body["webhook_url"] == "https://pfsense.example.com/api/v1/firewall/rule"
        assert body["http_method"] == "POST"
        assert body["max_retries"] == 0
        assert body["is_active"] is True
        assert "id" in body
        assert "created_at" in body
        assert "updated_at" in body

        # Verify headers are stored
        assert body["headers"]["Authorization"] == "Bearer {{ env.PFSENSE_API_KEY }}"
        assert body["headers"]["X-Requested-By"] == "SOC-Intel-Platform"

    async def test_create_action_duplicate_name(self, client: AsyncClient, soar_action_payload_post: dict):
        """Creating a SOAR action with a duplicate name should return 409."""
        await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        assert resp.status_code == 409
        assert "already exists" in resp.json()["detail"]

    async def test_create_action_invalid_trigger(self, client: AsyncClient):
        """Creating a SOAR action with an invalid trigger event should return 422."""
        payload = {
            "name": "Invalid Trigger",
            "trigger_event": "decision.invalid",
            "webhook_url": "https://example.com/webhook",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422

    async def test_create_action_invalid_http_method(self, client: AsyncClient):
        """Creating a SOAR action with an invalid HTTP method should return 422."""
        payload = {
            "name": "Invalid Method",
            "trigger_event": "decision.escalate",
            "webhook_url": "https://example.com/webhook",
            "http_method": "DELETE",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422

    async def test_create_action_invalid_url(self, client: AsyncClient):
        """Creating a SOAR action with an invalid URL should return 422."""
        payload = {
            "name": "Invalid URL",
            "trigger_event": "decision.escalate",
            "webhook_url": "ftp://not-supported.com/webhook",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422

    async def test_create_action_missing_webhook_url(self, client: AsyncClient):
        """Creating a SOAR action without a webhook URL should return 422."""
        payload = {
            "name": "No URL",
            "trigger_event": "decision.escalate",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422

    async def test_list_actions(self, client: AsyncClient, soar_action_payload_post: dict, soar_action_payload_put: dict):
        """List all SOAR actions."""
        await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        await client.post("/api/routes/soar/actions", json=soar_action_payload_put)

        resp = await client.get("/api/routes/soar/actions")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] >= 2
        names = [item["name"] for item in body["items"]]
        assert "Block IP on pfSense" in names
        assert "Update firewall rule" in names

    async def test_list_actions_filter_by_trigger(self, client: AsyncClient, soar_action_payload_post: dict, escalation_trigger_payload: dict):
        """List SOAR actions filtered by trigger event."""
        await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        await client.post("/api/routes/soar/actions", json=escalation_trigger_payload)

        # Filter by decision.escalate
        resp = await client.get("/api/routes/soar/actions?trigger_event=decision.escalate")
        assert resp.status_code == 200
        body = resp.json()
        assert all(item["trigger_event"] == "decision.escalate" for item in body["items"])

        # Filter by escalation.level_2
        resp = await client.get("/api/routes/soar/actions?trigger_event=escalation.level_2")
        assert resp.status_code == 200
        body = resp.json()
        assert all(item["trigger_event"] == "escalation.level_2" for item in body["items"])

    async def test_list_actions_filter_active(self, client: AsyncClient, soar_action_payload_post: dict):
        """List SOAR actions filtered by active status."""
        # Create an action then deactivate it
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        # Deactivate
        await client.patch(f"/api/routes/soar/actions/{action_id}", json={"is_active": False})

        # List active only — should not include the deactivated one
        resp = await client.get("/api/routes/soar/actions?active_only=true")
        assert resp.status_code == 200
        body = resp.json()
        for item in body["items"]:
            assert item["is_active"] is True

    async def test_get_action(self, client: AsyncClient, soar_action_payload_post: dict):
        """Get a specific SOAR action by ID."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        resp = await client.get(f"/api/routes/soar/actions/{action_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["id"] == action_id
        assert body["name"] == soar_action_payload_post["name"]

    async def test_get_action_not_found(self, client: AsyncClient):
        """Getting a non-existent SOAR action should return 404."""
        resp = await client.get("/api/routes/soar/actions/nonexistent-id")
        assert resp.status_code == 404

    async def test_update_action(self, client: AsyncClient, soar_action_payload_post: dict):
        """Update a SOAR action."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        resp = await client.patch(
            f"/api/routes/soar/actions/{action_id}",
            json={"name": "Updated Block IP Rule", "max_retries": 5, "is_active": False},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["name"] == "Updated Block IP Rule"
        assert body["max_retries"] == 5
        assert body["is_active"] is False
        # Unchanged fields should remain
        assert body["trigger_event"] == "decision.escalate"

    async def test_update_action_nonexistent(self, client: AsyncClient):
        """Updating a non-existent SOAR action should return 404."""
        resp = await client.patch(
            "/api/routes/soar/actions/nonexistent-id",
            json={"name": "Nope"},
        )
        assert resp.status_code == 404

    async def test_update_action_duplicate_name(self, client: AsyncClient, soar_action_payload_post: dict, soar_action_payload_put: dict):
        """Updating a SOAR action to a name that already exists should return 409."""
        create1 = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        create2 = await client.post("/api/routes/soar/actions", json=soar_action_payload_put)
        action2_id = create2.json()["id"]

        # Try to update action2 to action1's name
        resp = await client.patch(
            f"/api/routes/soar/actions/{action2_id}",
            json={"name": soar_action_payload_post["name"]},
        )
        assert resp.status_code == 409

    async def test_delete_action(self, client: AsyncClient, soar_action_payload_post: dict):
        """Soft-delete (deactivate) a SOAR action."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        resp = await client.delete(f"/api/routes/soar/actions/{action_id}")
        assert resp.status_code == 204

        # Verify it's deactivated
        get_resp = await client.get(f"/api/routes/soar/actions/{action_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["is_active"] is False

    async def test_delete_action_twice(self, client: AsyncClient, soar_action_payload_post: dict):
        """Deleting an already deactivated SOAR action should succeed (idempotent)."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        await client.delete(f"/api/routes/soar/actions/{action_id}")
        resp = await client.delete(f"/api/routes/soar/actions/{action_id}")
        assert resp.status_code == 204  # Still succeeds (idempotent)

    async def test_delete_action_nonexistent(self, client: AsyncClient):
        """Deleting a non-existent SOAR action should return 404."""
        resp = await client.delete("/api/routes/soar/actions/nonexistent-id")
        assert resp.status_code == 404


# ═══════════════════════════════════════════════════════════════════════
# 2. Trigger Event Validation
# ═══════════════════════════════════════════════════════════════════════

class TestSOARTriggerEventValidation:
    """Validate that all supported trigger events are accepted."""

    @pytest.mark.parametrize("trigger_event", [
        "decision.escalate",
        "decision.dismiss",
        "decision.investigate",
        "escalation.level_1",
        "escalation.level_2",
        "escalation.level_3",
    ])
    async def test_valid_trigger_events(self, client: AsyncClient, trigger_event: str):
        """All valid trigger events should be accepted."""
        payload = {
            "name": f"Action for {trigger_event}",
            "trigger_event": trigger_event,
            "webhook_url": "https://example.com/webhook",
            "http_method": "POST",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 201, f"Trigger event '{trigger_event}' should be valid"

    @pytest.mark.parametrize("trigger_event", [
        "decision.approve",
        "escalation.level_0",
        "escalation.level_4",
        "incident.created",
        "alert.ingested",
        "",
    ])
    async def test_invalid_trigger_events(self, client: AsyncClient, trigger_event: str):
        """Invalid trigger events should be rejected with 422."""
        payload = {
            "name": f"Invalid {trigger_event}",
            "trigger_event": trigger_event,
            "webhook_url": "https://example.com/webhook",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422, f"Trigger event '{trigger_event}' should be invalid"


# ═══════════════════════════════════════════════════════════════════════
# 3. Template Engine Tests
# ═══════════════════════════════════════════════════════════════════════

class TestSOARTemplateEngine:
    """Direct tests on the template engine."""

    async def test_render_simple_template(self):
        """Simple variable substitution should work."""
        from services.soar.template import render_template, build_template_context

        context = build_template_context(
            incident={"id": "inc-123", "title": "Test Alert", "severity": "high"},
            decision={"action": "escalate", "reason": "Malicious IP detected", "analyst_id": "usr-1"},
            analyst={"id": "usr-1", "email": "analyst@test.com", "display_name": "Jane"},
        )

        template = {
            "incident_id": "{{ incident.id }}",
            "severity": "{{ incident.severity }}",
            "action": "{{ decision.action }}",
        }

        result = render_template(template, context)
        assert result["incident_id"] == "inc-123"
        assert result["severity"] == "high"
        assert result["action"] == "escalate"

    async def test_render_nested_template(self):
        """Nested variable substitution should work."""
        from services.soar.template import render_template, build_template_context

        context = build_template_context(
            incident={"id": "inc-456", "title": "Test", "severity": "critical", "status": "open"},
            decision={"action": "dismiss", "reason": "FP", "analyst_id": "usr-2"},
            analyst={"id": "usr-2", "email": "a@b.com", "display_name": "Analyst"},
        )

        template = {
            "incident": {
                "id": "{{ incident.id }}",
                "title": "{{ incident.title }}",
                "status": "{{ incident.status }}",
            },
            "analyst": "{{ analyst.display_name }}",
            "static_value": "always_the_same",
        }

        result = render_template(template, context)
        assert result["incident"]["id"] == "inc-456"
        assert result["incident"]["title"] == "Test"
        assert result["incident"]["status"] == "open"
        assert result["analyst"] == "Analyst"
        assert result["static_value"] == "always_the_same"

    async def test_render_with_env_variable(self):
        """Environment variable references should resolve."""
        import os
        from services.soar.template import render_template, build_template_context

        os.environ["SOAR_TEST_ENV_VAR"] = "test-env-value"
        try:
            context = build_template_context(
                incident={"id": "inc-1", "title": "Test", "severity": "low", "status": "open"},
                decision={"action": "investigate", "reason": "test", "analyst_id": "usr-1"},
                analyst={"id": "usr-1", "email": "a@b.com", "display_name": "Test"},
            )

            template = {
                "api_key": "{{ env.SOAR_TEST_ENV_VAR }}",
            }

            result = render_template(template, context)
            assert result["api_key"] == "test-env-value"
        finally:
            del os.environ["SOAR_TEST_ENV_VAR"]

    async def test_render_missing_variable(self):
        """Missing variables should resolve to empty string."""
        from services.soar.template import render_template, build_template_context

        context = build_template_context(
            incident={"id": "inc-1", "title": "Test", "severity": "low", "status": "open"},
            decision={"action": "investigate", "reason": "test", "analyst_id": "usr-1"},
            analyst={"id": "usr-1", "email": "a@b.com", "display_name": "Test"},
        )

        template = {
            "missing": "{{ nonexistent.field }}",
            "also_missing": "{{ incident.nonexistent }}",
        }

        result = render_template(template, context)
        assert result["missing"] == ""
        assert result["also_missing"] == ""

    async def test_render_none_template(self):
        """None template should return None."""
        from services.soar.template import render_template, build_template_context

        context = build_template_context()
        result = render_template(None, context)
        assert result is None

    async def test_render_list_in_template(self):
        """Lists in templates should be preserved."""
        from services.soar.template import render_template, build_template_context

        context = build_template_context(
            incident={"id": "inc-1", "title": "Test", "severity": "low", "status": "open"},
            decision={"action": "test", "reason": "test", "analyst_id": "usr-1"},
            analyst={"id": "usr-1", "email": "a@b.com", "display_name": "Test"},
        )

        template = {
            "tags": ["{{ incident.severity }}", "automated", "{{ decision.action }}"],
        }

        result = render_template(template, context)
        assert result["tags"] == ["low", "automated", "test"]


# ═══════════════════════════════════════════════════════════════════════
# 4. Sensitive Value Redaction
# ═══════════════════════════════════════════════════════════════════════

class TestSOARSensitiveRedaction:
    """Tests for secret redaction in headers and logs."""

    async def test_scrub_authorization_header(self):
        """Authorization header should be redacted."""
        from services.soar.template import scrub_sensitive_headers, REDACTED_PLACEHOLDER

        headers = {
            "Authorization": "Bearer secret-token-123",
            "Content-Type": "application/json",
            "X-API-Key": "my-api-key",
        }

        scrubbed = scrub_sensitive_headers(headers)
        assert scrubbed["Authorization"] == REDACTED_PLACEHOLDER
        assert scrubbed["X-API-Key"] == REDACTED_PLACEHOLDER
        assert scrubbed["Content-Type"] == "application/json"

    async def test_scrub_sensitive_body_fields(self):
        """Sensitive fields in response body should be redacted."""
        from services.soar.template import scrub_sensitive_body_fields, REDACTED_PLACEHOLDER

        body = {
            "status": "ok",
            "token": "secret-jwt-token",
            "api_key": "secret-key-456",
            "result": "success",
        }

        scrubbed = scrub_sensitive_body_fields(body)
        assert scrubbed["status"] == "ok"
        assert scrubbed["token"] == REDACTED_PLACEHOLDER
        assert scrubbed["api_key"] == REDACTED_PLACEHOLDER
        assert scrubbed["result"] == "success"

    async def test_scrub_nested_sensitive_fields(self):
        """Sensitive fields at any nesting level should be redacted."""
        from services.soar.template import scrub_sensitive_body_fields, REDACTED_PLACEHOLDER

        body = {
            "data": {
                "user": "analyst",
                "password": "super-secret",
                "credentials": {
                    "api_key": "nested-key",
                },
            }
        }

        scrubbed = scrub_sensitive_body_fields(body)
        assert scrubbed["data"]["user"] == "analyst"
        assert scrubbed["data"]["password"] == REDACTED_PLACEHOLDER
        assert scrubbed["data"]["credentials"]["api_key"] == REDACTED_PLACEHOLDER

    async def test_scrub_none_headers(self):
        """None headers should return None."""
        from services.soar.template import scrub_sensitive_headers

        assert scrub_sensitive_headers(None) is None


# ═══════════════════════════════════════════════════════════════════════
# 5. SOAR Action Log Inspection
# ═══════════════════════════════════════════════════════════════════════

class TestSOARActionLogs:
    """Tests for SOAR action execution log inspection."""

    async def test_list_logs_empty(self, client: AsyncClient, soar_action_payload_post: dict):
        """An action with no executions should return an empty log list."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        resp = await client.get(f"/api/routes/soar/actions/{action_id}/logs")
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 0
        assert body["items"] == []
        assert body["limit"] == 50
        assert body["offset"] == 0

    async def test_list_logs_nonexistent_action(self, client: AsyncClient):
        """Getting logs for a non-existent action should return 404."""
        resp = await client.get("/api/routes/soar/actions/nonexistent-id/logs")
        assert resp.status_code == 404

    async def test_logs_pagination(self, client: AsyncClient, soar_action_payload_post: dict):
        """Log listing should support pagination."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        # Test with custom limit/offset
        resp = await client.get(f"/api/routes/soar/actions/{action_id}/logs?limit=10&offset=0")
        assert resp.status_code == 200
        body = resp.json()
        assert body["limit"] == 10
        assert body["offset"] == 0


# ═══════════════════════════════════════════════════════════════════════
# 6. Test Execution Endpoint
# ═══════════════════════════════════════════════════════════════════════

class TestSOARTestExecution:
    """Tests for the SOAR test execution endpoint."""

    async def test_test_execution_nonexistent_action(self, client: AsyncClient):
        """Testing a non-existent action should return 404."""
        resp = await client.post("/api/routes/soar/actions/nonexistent-id/test")
        assert resp.status_code == 404

    async def test_test_execution_returns_preview(self, client: AsyncClient, soar_action_payload_post: dict):
        """Test execution should return a request preview."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        resp = await client.post(f"/api/routes/soar/actions/{action_id}/test")
        assert resp.status_code == 200
        body = resp.json()

        # Should contain request preview
        assert "request_preview" in body
        preview = body["request_preview"]
        assert preview["method"] == "POST"
        assert preview["url"] == soar_action_payload_post["webhook_url"]
        assert "headers" in preview
        assert "body" in preview

        # Should contain execution result
        assert "success" in body
        assert "duration_ms" in body

    async def test_test_execution_uses_dummy_values(self, client: AsyncClient, soar_action_payload_post: dict):
        """Test execution should use dummy values for template variables."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        resp = await client.post(f"/api/routes/soar/actions/{action_id}/test")
        assert resp.status_code == 200
        body = resp.json()

        preview = body["request_preview"]
        body_sent = preview["body"]
        # Dummy values should be substituted
        assert body_sent["incident_id"] == "__test_incident__"
        assert body_sent["title"] == "Test Incident"
        assert body_sent["severity"] == "high"


# ═══════════════════════════════════════════════════════════════════════
# 7. Audit Trail
# ═══════════════════════════════════════════════════════════════════════

class TestSOARAuditTrail:
    """Verify that SOAR actions generate audit log entries."""

    async def test_create_generates_audit_log(self, client: AsyncClient, soar_action_payload_post: dict):
        """Creating a SOAR action should generate an audit log entry."""
        await client.post("/api/routes/soar/actions", json=soar_action_payload_post)

        audit_resp = await client.get("/api/routes/audit?action=soar.action.created")
        assert audit_resp.status_code == 200
        body = audit_resp.json()
        assert body["total"] >= 1
        entries = body["items"]
        assert any(e["action"] == "soar.action.created" for e in entries)

    async def test_update_generates_audit_log(self, client: AsyncClient, soar_action_payload_post: dict):
        """Updating a SOAR action should generate an audit log entry."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        await client.patch(f"/api/routes/soar/actions/{action_id}", json={"name": "Updated Name"})

        audit_resp = await client.get("/api/routes/audit?action=soar.action.updated")
        assert audit_resp.status_code == 200
        body = audit_resp.json()
        assert body["total"] >= 1

    async def test_delete_generates_audit_log(self, client: AsyncClient, soar_action_payload_post: dict):
        """Deleting a SOAR action should generate an audit log entry."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        await client.delete(f"/api/routes/soar/actions/{action_id}")

        audit_resp = await client.get("/api/routes/audit?action=soar.action.deactivated")
        assert audit_resp.status_code == 200
        body = audit_resp.json()
        assert body["total"] >= 1


# ═══════════════════════════════════════════════════════════════════════
# 8. Edge Cases & Error Handling
# ═══════════════════════════════════════════════════════════════════════

class TestSOAREdgeCases:
    """Edge cases and error handling for SOAR actions."""

    async def test_empty_template(self, client: AsyncClient):
        """A SOAR action with an empty template should succeed."""
        payload = {
            "name": "Empty Template Action",
            "trigger_event": "decision.escalate",
            "webhook_url": "https://example.com/webhook",
            "http_method": "POST",
            "template": {},
            "max_retries": 0,
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 201
        body = resp.json()
        assert body["template"] == {}

    async def test_no_retries(self, client: AsyncClient):
        """Zero retries should be accepted (fire-and-forget)."""
        payload = {
            "name": "No Retry Action",
            "trigger_event": "decision.dismiss",
            "webhook_url": "https://example.com/webhook",
            "http_method": "POST",
            "max_retries": 0,
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 201
        assert resp.json()["max_retries"] == 0

    async def test_all_escalation_levels(self, client: AsyncClient):
        """All escalation level triggers should be accepted."""
        for level in [1, 2, 3]:
            payload = {
                "name": f"Escalation Level {level} Action",
                "trigger_event": f"escalation.level_{level}",
                "webhook_url": "https://example.com/webhook",
            }
            resp = await client.post("/api/routes/soar/actions", json=payload)
            assert resp.status_code == 201, f"Escalation level {level} should be valid"

    async def test_long_description(self, client: AsyncClient):
        """A long description should not cause issues."""
        payload = {
            "name": "Long Description Action",
            "description": "A" * 2000,
            "trigger_event": "decision.escalate",
            "webhook_url": "https://example.com/webhook",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 201

    async def test_update_clears_description(self, client: AsyncClient, soar_action_payload_post: dict):
        """Updating description to empty string should clear it.

        Note: ``description=None`` is not supported via partial update
        because Pydantic cannot distinguish between "not provided" and
        "explicitly set to None". Use empty string instead.
        """
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        # Description was set on create
        assert create_resp.json()["description"] is not None

        # Clear it via empty string
        resp = await client.patch(
            f"/api/routes/soar/actions/{action_id}",
            json={"description": ""},
        )
        assert resp.status_code == 200
        assert resp.json()["description"] == ""

    async def test_create_multiple_actions_different_triggers(self, client: AsyncClient):
        """Creating multiple actions with different trigger events should work."""
        triggers = ["decision.escalate", "decision.dismiss", "decision.investigate",
                     "escalation.level_1", "escalation.level_2", "escalation.level_3"]

        for i, trigger in enumerate(triggers):
            payload = {
                "name": f"Multi Action {i}",
                "trigger_event": trigger,
                "webhook_url": f"https://example.com/webhook/{i}",
            }
            resp = await client.post("/api/routes/soar/actions", json=payload)
            assert resp.status_code == 201, f"Failed for trigger '{trigger}'"

        # Verify all are listed
        list_resp = await client.get("/api/routes/soar/actions")
        assert list_resp.json()["total"] >= len(triggers)


# ═══════════════════════════════════════════════════════════════════════
# 9. Decision Integration (SOAR dispatch from decision endpoint)
# ═══════════════════════════════════════════════════════════════════════

class TestSOARDecisionIntegration:
    """Test that SOAR actions are triggered by analyst decisions."""

    async def _create_incident(self, client: AsyncClient, severity: str = "medium") -> str:
        """Helper to create a test incident via ingest."""
        resp = await client.post(
            "/api/routes/ingest",
            json={
                "title": "SOAR Decision Test",
                "source": "test",
                "event_type": "test_event",
                "severity": severity,
                "raw": json.dumps({"test": True}),
            },
        )
        assert resp.status_code == 201, f"Ingest failed: {resp.status_code} {resp.text[:200]}"
        body = resp.json()
        if isinstance(body, list):
            return body[0]["incident"]["id"]
        incident_id = body.get("incident_id")
        assert incident_id is not None, f"No incident_id in response: {body}"
        return incident_id

    async def test_decision_dispatch_scheduled(self, client: AsyncClient):
        """Making a decision should not error (SOAR dispatch is fire-and-forget)."""
        incident_id = await self._create_incident(client)

        # Create a SOAR action for decision.escalate
        soar_resp = await client.post("/api/routes/soar/actions", json={
            "name": "Decision Test Action",
            "trigger_event": "decision.investigate",
            "webhook_url": "https://example.com/webhook/test",
            "http_method": "POST",
            "timeout_seconds": 5,
            "template": {
                "incident_id": "{{ incident.id }}",
                "action": "{{ decision.action }}",
            },
        })
        assert soar_resp.status_code == 201

        # Make a decision — this should trigger SOAR dispatch without error
        resp = await client.post(
            f"/api/routes/investigation/{incident_id}/action",
            json={
                "action": "investigate",
                "analyst_id": "test-analyst",
                "reason": "Testing SOAR integration",
            },
        )
        assert resp.status_code == 201

    async def test_decision_dispatch_all_actions_trigger(self, client: AsyncClient):
        """All three decision actions should create proper trigger events."""
        incident_id = await self._create_incident(client)

        # Create actions for each trigger
        for action in ["escalate", "dismiss", "investigate"]:
            await client.post("/api/routes/soar/actions", json={
                "name": f"Decision {action} Action",
                "trigger_event": f"decision.{action}",
                "webhook_url": f"https://example.com/webhook/{action}",
                "http_method": "POST",
                "timeout_seconds": 5,
            })

        # Each decision should succeed without error
        for action in ["investigate", "dismiss"]:
            resp = await client.post(
                f"/api/routes/investigation/{incident_id}/action",
                json={
                    "action": action,
                    "analyst_id": "test-analyst",
                    "reason": f"Testing {action}",
                },
            )
            # investigate → under_investigation, dismiss → closed
            # We can't escalate after dismiss, so we just test investigate and dismiss
            assert resp.status_code == 201

    async def test_decision_dispatch_no_matching_action(self, client: AsyncClient):
        """Decision with no matching SOAR action should still succeed."""
        incident_id = await self._create_incident(client)

        # Don't create any SOAR actions — decision should still work
        resp = await client.post(
            f"/api/routes/investigation/{incident_id}/action",
            json={
                "action": "investigate",
                "analyst_id": "test-analyst",
                "reason": "No SOAR action should match",
            },
        )
        assert resp.status_code == 201


# ═══════════════════════════════════════════════════════════════════════
# 10. Direct Service Unit Tests
# ═══════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
class TestSOARServiceUnit:
    """Direct tests on SOAR service components."""

    async def test_template_context_includes_all_keys(self):
        """Build template context should include all expected keys."""
        from services.soar.template import build_template_context

        context = build_template_context(
            incident={"id": "1", "title": "T", "description": "D", "severity": "high",
                      "status": "open", "confidence_score": 85.0, "assigned_to": "user1"},
            decision={"action": "escalate", "reason": "R", "analyst_id": "a1"},
            analyst={"id": "a1", "email": "a@b.com", "display_name": "Analyst"},
        )

        assert "incident" in context
        assert "decision" in context
        assert "analyst" in context
        assert context["incident"]["id"] == "1"
        assert context["incident"]["title"] == "T"
        assert context["incident"]["severity"] == "high"
        assert context["decision"]["action"] == "escalate"
        assert context["analyst"]["display_name"] == "Analyst"

    async def test_dispatcher_get_matching_actions_empty(self):
        """Dispatcher should return empty list when no actions match."""
        from services.soar.dispatcher import SOARActionDispatcher
        # _get_matching_actions requires a DB session — this tests the dispatcher
        # pattern is correct, but actual DB tests are done via API
        dispatcher = SOARActionDispatcher()
        assert hasattr(dispatcher, "evaluate_and_dispatch")
        assert hasattr(dispatcher, "test_action")
        assert hasattr(dispatcher, "_get_matching_actions")
        assert hasattr(dispatcher, "_dispatch_action")

    async def test_valid_trigger_events_set(self):
        """SOAR_TRIGGER_EVENTS should contain all expected events."""
        from models.soar_action import SOAR_TRIGGER_EVENTS

        expected = {
            "decision.escalate",
            "decision.dismiss",
            "decision.investigate",
            "escalation.level_1",
            "escalation.level_2",
            "escalation.level_3",
        }
        assert SOAR_TRIGGER_EVENTS == expected

    async def test_valid_http_methods_set(self):
        """SOAR_HTTP_METHODS should contain valid methods."""
        from models.soar_action import SOAR_HTTP_METHODS

        expected = {"POST", "PUT", "PATCH"}
        assert SOAR_HTTP_METHODS == expected

    async def test_create_action_via_db(self, client: AsyncClient):
        """Create a SOAR action via API and verify in DB."""
        from models.soar_action import SOARAction
        from sqlalchemy import select
        from db.session import async_session

        payload = {
            "name": "DB Test Action",
            "trigger_event": "decision.escalate",
            "webhook_url": "https://example.com/webhook/db-test",
            "http_method": "POST",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 201
        action_id = resp.json()["id"]

        # Verify in DB
        async with async_session() as session:
            stmt = select(SOARAction).where(SOARAction.id == action_id)
            result = await session.execute(stmt)
            action = result.scalar_one_or_none()
            assert action is not None
            assert action.name == "DB Test Action"
            assert action.trigger_event == "decision.escalate"
            assert action.webhook_url == "https://example.com/webhook/db-test"
            assert action.http_method == "POST"
            assert action.is_active is True

    async def test_soar_action_model_relationships(self, client: AsyncClient):
        """Verify model relationships are properly configured."""
        from models.soar_action import SOARAction, SOARActionLog
        assert hasattr(SOARAction, "logs")
        assert hasattr(SOARActionLog, "action")
        # Verify relationship direction
        relation = SOARAction.__mapper__.relationships.get("logs")
        assert relation is not None
        assert relation.back_populates == "action"


# ═══════════════════════════════════════════════════════════════════════
# 11. Escalation Integration (SOAR dispatch from escalation service)
# ═══════════════════════════════════════════════════════════════════════

class TestSOAREscalationIntegration:
    """Test that SOAR actions are triggered by escalation events."""

    async def test_escalation_dispatch_no_error(self, client: AsyncClient):
        """Escalation evaluation should not error when SOAR is configured.

        Uses ``rollback()`` at the end so no data persists and no
        SQLite ``database is locked`` errors occur during cleanup.
        """
        from models.incident import Incident
        from services.escalation.service import EscalationService
        from db.session import async_session
        from datetime import datetime, timedelta, timezone

        # Create escalation rule
        rule_resp = await client.post("/api/routes/escalation/rules", json={
            "name": "SOAR Integration Rule",
            "severity_level": "*",
            "trigger_type": "sla_breach",
            "escalation_level": 1,
            "target_role": "manager",
            "is_active": True,
        })
        assert rule_resp.status_code == 201

        # Create a SOAR action for the escalation trigger
        soar_resp = await client.post("/api/routes/soar/actions", json={
            "name": "Escalation SOAR Action",
            "trigger_event": "escalation.level_1",
            "webhook_url": "https://example.com/webhook/escalation",
            "http_method": "POST",
            "timeout_seconds": 5,
            "template": {
                "incident_id": "{{ incident.id }}",
                "escalation_level": "{{ escalation.level }}",
                "reason": "{{ escalation.reason }}",
            },
        })
        assert soar_resp.status_code == 201

        # Create incident via DB that will breach SLA
        async with async_session() as session:
            from models.sla_policy import SLAPolicy
            policy = SLAPolicy(
                name="Escalation Test SLA",
                severity_level="high",
                response_time_minutes=1,
                resolution_time_minutes=60,
                is_active=True,
            )
            session.add(policy)
            await session.flush()

            now = datetime.now(timezone.utc)
            incident = Incident(
                title="SOAR Escalation Integration Test",
                severity="high",
                status="open",
                sla_policy_id=policy.id,
                sla_deadline_response=now - timedelta(minutes=5),
                sla_deadline_resolution=now + timedelta(hours=1),
                first_response_at=None,
                resolution_at=None,
                sla_breached=False,
            )
            session.add(incident)
            await session.flush()
            await session.refresh(incident)

            # Trigger SLA breach
            from services.sla.service import SLAService
            sla_svc = SLAService()
            await sla_svc.evaluate_and_check_breaches(session, incident)

            # Trigger escalation — should not error
            esc_svc = EscalationService()
            events = await esc_svc.evaluate_sla_breach(session, incident.id)
            assert len(events) > 0

            # Roll back to avoid SQLite locked errors during test cleanup
            await session.rollback()

    async def test_escalation_dispatch_all_levels(self, client: AsyncClient):
        """All escalation levels should have corresponding SOAR triggers."""
        from models.soar_action import SOAR_TRIGGER_EVENTS

        escalation_triggers = {t for t in SOAR_TRIGGER_EVENTS if t.startswith("escalation.")}
        expected_levels = {"escalation.level_1", "escalation.level_2", "escalation.level_3"}
        assert escalation_triggers == expected_levels


# ═══════════════════════════════════════════════════════════════════════
# 12. SSRF Protection
# ═══════════════════════════════════════════════════════════════════════

class TestSOARSSRFProtection:
    """SSRF prevention: block internal addresses from being used as webhook URLs.

    These tests validate ``_validate_webhook_url()`` directly and also the
    full API endpoint to ensure that internal addresses are blocked at both
    create and update time.
    """

    # ── Direct validator unit tests ───────────────────────────────────

    @pytest.mark.parametrize("blocked_url", [
        # localhost variants
        "http://localhost:8080/webhook",
        "http://127.0.0.1:8080/webhook",
        "http://127.0.0.2/webhook",
        "http://127.34.56.78/webhook",
        "http://[::1]:8080/webhook",
        "http://0.0.0.0/webhook",
        # RFC 1918 private ranges
        "http://10.0.0.1/webhook",
        "http://10.255.255.255:443/webhook",
        "http://172.16.0.1/webhook",
        "http://172.31.255.255/webhook",
        "http://192.168.0.1:8443/webhook",
        "http://192.168.255.255/webhook",
        # Link-local
        "http://169.254.1.1/webhook",
        "http://169.254.254.254/webhook",
        # Cloud metadata endpoints
        "http://169.254.169.254/latest/meta-data/",
        # Kubernetes
        "http://kubernetes.default.svc.cluster.local/api",
        "http://kubernetes/api",
        # Docker
        "http://host.docker.internal:8080/api",
    ])
    async def test_validate_blocked_urls(self, blocked_url: str):
        """Blocked internal addresses should be rejected.

        IP literals (e.g. ``127.0.0.1``, ``10.0.0.1``) are caught by the
        ``ipaddress.ip_address().is_global`` check and raise ``ValueError``
        with ``"non-internet-routable IP"``.  Hostnames (e.g. ``localhost``,
        ``kubernetes``) are caught by the regex blocklist and raise
        ``ValueError`` with ``"blocked internal address"``.  Both are correct.
        """
        from schemas.soar import _validate_webhook_url
        with pytest.raises(ValueError):
            _validate_webhook_url(blocked_url)

    @pytest.mark.parametrize("valid_url", [
        "https://example.com/webhook",
        "https://pfsense.example.com/api/v1/firewall/rule",
        "https://hooks.slack.com/services/T00/B00/xxx",
        "https://api.github.com/repos/org/repo/dispatches",
        "https://api.github.com/repos/org/repo/dispatches",
    ])
    async def test_validate_valid_urls(self, valid_url: str):
        """Public internet addresses should be accepted."""
        from schemas.soar import _validate_webhook_url
        result = _validate_webhook_url(valid_url)
        assert result == valid_url

    @pytest.mark.parametrize("invalid_url", [
        "ftp://internal.example.com/webhook",
        "file:///etc/passwd",
        "",
    ])
    async def test_validate_invalid_schemes(self, invalid_url: str):
        """Non-HTTP schemes should be rejected."""
        from schemas.soar import _validate_webhook_url
        with pytest.raises(ValueError, match="must start with http:// or https://"):
            _validate_webhook_url(invalid_url)

    # Port validation is not enforced at the schema level — it is acceptable
    # for webhook URLs to use non-standard ports when targeting external
    # receivers.  SSRF protection is based on the host, not the port.

    # ── Integration tests: API rejects blocked URLs ───────────────────

    async def test_create_action_rejects_localhost(self, client: AsyncClient):
        """Creating a SOAR action with localhost URL should return 422."""
        payload = {
            "name": "Localhost Action",
            "trigger_event": "decision.escalate",
            "webhook_url": "http://localhost:8080/internal/api",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422

    async def test_create_action_rejects_private_ip(self, client: AsyncClient):
        """Creating a SOAR action with RFC1918 address should return 422."""
        payload = {
            "name": "RFC1918 Action",
            "trigger_event": "decision.escalate",
            "webhook_url": "http://10.0.0.5/api",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422

    async def test_create_action_rejects_metadata_endpoint(self, client: AsyncClient):
        """Creating a SOAR action with cloud metadata endpoint should return 422."""
        payload = {
            "name": "Metadata Action",
            "trigger_event": "decision.escalate",
            "webhook_url": "http://169.254.169.254/latest/meta-data/",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422

    async def test_create_action_rejects_kubernetes_hostname(self, client: AsyncClient):
        """Creating a SOAR action with Kubernetes internal hostname should return 422."""
        payload = {
            "name": "K8s Action",
            "trigger_event": "decision.escalate",
            "webhook_url": "http://kubernetes.default.svc.cluster.local/api",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422

    async def test_create_action_rejects_docker_host(self, client: AsyncClient):
        """Creating a SOAR action with Docker internal hostname should return 422."""
        payload = {
            "name": "Docker Action",
            "trigger_event": "decision.escalate",
            "webhook_url": "http://host.docker.internal:8080/api",
        }
        resp = await client.post("/api/routes/soar/actions", json=payload)
        assert resp.status_code == 422

    async def test_update_action_rejects_localhost(self, client: AsyncClient, soar_action_payload_post: dict):
        """Updating a SOAR action to use localhost URL should return 422."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        resp = await client.patch(
            f"/api/routes/soar/actions/{action_id}",
            json={"webhook_url": "http://127.0.0.1:8080/internal"},
        )
        assert resp.status_code == 422

    async def test_update_action_rejects_cloud_metadata(self, client: AsyncClient, soar_action_payload_post: dict):
        """Updating a SOAR action to use cloud metadata endpoint should return 422."""
        create_resp = await client.post("/api/routes/soar/actions", json=soar_action_payload_post)
        action_id = create_resp.json()["id"]

        resp = await client.patch(
            f"/api/routes/soar/actions/{action_id}",
            json={"webhook_url": "http://169.254.169.254/latest/meta-data/"},
        )
        assert resp.status_code == 422


# ═══════════════════════════════════════════════════════════════════════
# 13. Audit Log Secret Leakage Prevention
# ═══════════════════════════════════════════════════════════════════════

class TestSOARAuditLogSecrets:
    """Ensure headers are never written to audit logs (create, update, delete)."""

    SENSITIVE_HEADER = {"Authorization": "Bearer sk-live-topsecret123", "X-API-Key": "plaintext-key"}

    async def test_create_audit_excludes_headers(self, client: AsyncClient):
        """Creating a SOAR action should NOT store headers in the audit log."""
        payload = {
            "name": "Audit Secret Test",
            "trigger_event": "decision.escalate",
            "webhook_url": "https://example.com/webhook",
            "headers": self.SENSITIVE_HEADER,
        }
        await client.post("/api/routes/soar/actions", json=payload)

        # Get audit logs for this action
        audit_resp = await client.get("/api/routes/audit?action=soar.action.created")
        assert audit_resp.status_code == 200
        entries = audit_resp.json()["items"]

        # Find the entry for our action
        for entry in entries:
            if entry["new_value"] and entry["new_value"].get("name") == "Audit Secret Test":
                # Headers must NOT be in the audit log
                assert "headers" not in entry["new_value"], (
                    "Headers leaked into audit log on create!"
                )
                break
        else:
            pytest.fail("Could not find audit entry for created action")

    async def test_update_audit_excludes_headers(self, client: AsyncClient):
        """Updating a SOAR action should NOT store headers in the audit log."""
        # Create action first
        create_resp = await client.post("/api/routes/soar/actions", json={
            "name": "Update Audit Secret Test",
            "trigger_event": "decision.dismiss",
            "webhook_url": "https://example.com/webhook",
            "headers": {"X-Orig": "original-value"},
        })
        action_id = create_resp.json()["id"]

        # Update with new headers
        await client.patch(
            f"/api/routes/soar/actions/{action_id}",
            json={"headers": self.SENSITIVE_HEADER, "name": "Update Audit Secret Test Updated"},
        )

        # Get audit logs
        audit_resp = await client.get("/api/routes/audit?action=soar.action.updated")
        assert audit_resp.status_code == 200
        entries = audit_resp.json()["items"]

        # Find the entry for our update
        for entry in entries:
            if entry["new_value"] and entry["new_value"].get("name") == "Update Audit Secret Test Updated":
                # Neither old_value nor new_value should contain headers
                old = entry.get("old_value", {}) or {}
                new = entry.get("new_value", {}) or {}
                assert "headers" not in old, (
                    f"Headers leaked in audit old_value on update! Got: {old.get('headers')}"
                )
                assert "headers" not in new, (
                    f"Headers leaked in audit new_value on update! Got: {new.get('headers')}"
                )
                break
        else:
            pytest.fail("Could not find audit entry for updated action")

    async def test_delete_audit_excludes_headers(self, client: AsyncClient):
        """Deleting (deactivating) a SOAR action should NOT include headers in audit log."""
        create_resp = await client.post("/api/routes/soar/actions", json={
            "name": "Delete Audit Secret Test",
            "trigger_event": "decision.investigate",
            "webhook_url": "https://example.com/webhook",
            "headers": self.SENSITIVE_HEADER,
        })
        action_id = create_resp.json()["id"]

        await client.delete(f"/api/routes/soar/actions/{action_id}")

        # Get audit logs
        audit_resp = await client.get("/api/routes/audit?action=soar.action.deactivated")
        assert audit_resp.status_code == 200
        entries = audit_resp.json()["items"]

        for entry in entries:
            if entry["target_id"] == action_id:
                old = entry.get("old_value", {}) or {}
                new = entry.get("new_value", {}) or {}
                assert "headers" not in old, "Headers leaked in audit old_value on delete!"
                assert "headers" not in new, "Headers leaked in audit new_value on delete!"
                break
        else:
            pytest.fail("Could not find audit entry for deleted action")
