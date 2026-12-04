"""Structured output from the Jira story agent."""

from pydantic import BaseModel, Field


class Story(BaseModel):
    key: str = Field(description="JIRA issue key, e.g. PROJ-101")
    found: bool = Field(description="False if the issue could not be fetched (not found, no permission ...)")
    error: str | None = Field(default=None, description="Reason when found is False")
    title: str | None = Field(default=None, description="Issue summary")
    issue_type: str | None = None
    status: str | None = None
    priority: str | None = None
    assignee: str | None = None
    reporter: str | None = None
    description: str | None = Field(default=None, description="Short, faithful summary of the description")
    acceptance_criteria: list[str] = Field(default_factory=list, description="Empty if none are present")
    labels: list[str] = Field(default_factory=list)
    components: list[str] = Field(default_factory=list)


class StoryReport(BaseModel):
    stories: list[Story]
