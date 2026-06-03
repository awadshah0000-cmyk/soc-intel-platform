"""Pydantic schemas for Jira integration requests and responses."""

from pydantic import BaseModel, Field, model_validator


class JiraLinkRequest(BaseModel):
    """Payload for linking an incident to a Jira issue.

    If ``jira_issue_key`` is provided, links an existing Jira issue.
    Otherwise, creates a new Jira issue via the Jira API.
    """

    incident_id: str = Field(..., description="SOC incident ID")
    jira_issue_key: str | None = Field(
        None, description="Existing Jira issue key to link (e.g. SEC-123)"
    )
    jira_issue_url: str | None = Field(
        None, description="Existing Jira issue URL (required if jira_issue_key is set)"
    )
    project_key: str | None = Field(
        None, description="Jira project key (defaults to JIRA_DEFAULT_PROJECT_KEY)"
    )
    issue_type: str = Field(default="task", description="Jira issue type")

    @model_validator(mode="after")
    def _validate_link_or_url(self) -> "JiraLinkRequest":
        """If jira_issue_key is provided, jira_issue_url is required and must be valid."""
        if self.jira_issue_key is not None:
            if not self.jira_issue_url:
                raise ValueError(
                    "jira_issue_url is required when jira_issue_key is provided"
                )
            # Basic URL safety check
            if not self.jira_issue_url.startswith(("http://", "https://")):
                raise ValueError(
                    "jira_issue_url must be a valid HTTP or HTTPS URL"
                )
        return self


class JiraStatusResponse(BaseModel):
    """Jira link status for an incident."""

    incident_id: str
    jira_issue_key: str | None = None
    jira_issue_url: str | None = None


class JiraLinkResponse(BaseModel):
    """Response after successfully linking an incident to Jira."""

    incident_id: str
    jira_issue_key: str
    jira_issue_url: str
