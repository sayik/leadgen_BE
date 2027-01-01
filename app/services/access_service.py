from dataclasses import dataclass
from uuid import UUID

from app.configure.config import settings
from app.constants.enum import UserRole


@dataclass(frozen=True)
class Viewer:
    employee_id: UUID
    role: UserRole
    organization_id: str
    team_ids: frozenset[str] = frozenset()

    def same_organization(self, row: dict) -> bool:
        # Legacy data belongs only to the original single-workspace deployment.
        return row.get("organization_id", "default") == self.organization_id

    def assigned(self, row: dict) -> bool:
        if not self.same_organization(row):
            return False
        if self.role == UserRole.admin:
            return True
        if self.role == UserRole.manager:
            return row.get("assigned_team_id") in self.team_ids
        return row.get("assigned_employee_id") == str(self.employee_id)

    def permits(self, row: dict, assignments: dict[str, dict]) -> bool:
        if not self.same_organization(row):
            return False
        if self.role == UserRole.admin:
            return True
        if row["SK"] == "COMMUNICATION" or row["SK"].startswith("FOLLOWUP#"):
            return self.assigned(row)
        assignment = assignments.get(row["PK"])
        return bool(assignment and self.assigned(assignment))


def resolve_viewer(employee_id: UUID, profile: dict | None) -> Viewer | None:
    if not profile or profile.get("is_active") is not True:
        return None
    if not settings.ORGANIZATION_ID or profile.get("organization_id") != settings.ORGANIZATION_ID:
        return None
    try:
        role = UserRole(profile.get("role"))
    except ValueError:
        return None
    teams = profile.get("team_ids", [])
    if not isinstance(teams, (list, set)) or not all(
        isinstance(t, str) and t.strip() for t in teams
    ):
        return None
    return Viewer(employee_id, role, settings.ORGANIZATION_ID, frozenset(teams))
