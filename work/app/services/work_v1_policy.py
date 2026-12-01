"""Default-deny permissions for the finite Work coding worker."""

from __future__ import annotations

from dataclasses import dataclass

CAPABILITIES = frozenset({"read_repo", "write_repo", "run_tests", "run_command"})


@dataclass(frozen=True)
class CodingGrant:
    username: str
    project_id: str
    capabilities: frozenset[str]
    path_prefix: str = ""

    @classmethod
    def from_record(cls, value: dict) -> "CodingGrant":
        capabilities = frozenset(value.get("capabilities") or [])
        if not capabilities <= CAPABILITIES:
            raise ValueError("The coding grant contains an unsupported capability.")
        prefix = str(value.get("path_prefix") or "")
        if prefix and (prefix.startswith("/") or "\\" in prefix or ".." in prefix.split("/")):
            raise ValueError("The coding grant path must be a relative repository prefix.")
        return cls(str(value.get("username") or ""), str(value.get("project_id") or ""), capabilities, prefix)

    def permits(self, username: str, project_id: str, capability: str, path: str | None = None) -> bool:
        if username != self.username or project_id != self.project_id or capability not in self.capabilities:
            return False
        if path is None or not self.path_prefix:
            return True
        normalized = path.replace("\\", "/")
        return normalized == self.path_prefix or normalized.startswith(self.path_prefix.rstrip("/") + "/")


def require_permission(grant: CodingGrant, username: str, project_id: str, capability: str, path: str | None = None) -> None:
    if not grant.permits(username, project_id, capability, path):
        raise PermissionError(f"Coding job permission denied: {capability}.")
