"""Human-readable rendering for Jira story reports."""

from jira_stories.models import StoryReport


def render(report: StoryReport):
    out = []
    for s in report.stories:
        if not s.found:
            out.append(f"{s.key}\n  Not fetched: {s.error}\n")
            continue
        criteria = "\n".join(f"    - {c}" for c in s.acceptance_criteria) or "    - not found"
        out.append(
            f"{s.key} - {s.title}\n"
            f"  Type / Status / Priority: {s.issue_type} / {s.status} / {s.priority}\n"
            f"  Assignee / Reporter:      {s.assignee} / {s.reporter}\n"
            f"  Description: {s.description}\n"
            f"  Acceptance criteria:\n{criteria}\n"
            f"  Labels / Components: {', '.join(s.labels) or '-'} / {', '.join(s.components) or '-'}\n"
        )
    return "\n".join(out)
