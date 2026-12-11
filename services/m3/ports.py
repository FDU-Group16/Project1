from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Actor:
    id: str
    name: str
    role: str
    permissions: frozenset[str]
    department_id: str | None = None
    bearer: str = field(default="", repr=False, compare=False)

    def can(self, capability):
        return f"repair:{capability}" in self.permissions

    def public(self):
        return {"id": self.id, "name": self.name, "role": self.role}


class Directory(Protocol):
    def authenticate(self, token: str) -> Actor | None: ...
    def rooms(self, actor: Actor) -> list[dict]: ...
    def technicians(self, actor: Actor) -> list[Actor]: ...
