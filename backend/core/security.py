from collections.abc import Mapping
from enum import IntEnum, StrEnum
from hmac import compare_digest

from pydantic import BaseModel, ConfigDict

from backend.core.errors import ForbiddenError


class Role(IntEnum):
    HR_VIEWER = 0
    HR_ANALYST = 1
    HR_ADMIN = 2


class RoleName(StrEnum):
    HR_VIEWER = "hr_viewer"
    HR_ANALYST = "hr_analyst"
    HR_ADMIN = "hr_admin"


ROLE_NAME_TO_ROLE = {
    RoleName.HR_VIEWER: Role.HR_VIEWER,
    RoleName.HR_ANALYST: Role.HR_ANALYST,
    RoleName.HR_ADMIN: Role.HR_ADMIN,
}


class Principal(BaseModel):
    model_config = ConfigDict(frozen=True)

    key_id: str
    role: Role
    tenant: str


class APIKeyManager:
    def __init__(self, keys: Mapping[str, Mapping[str, str]]) -> None:
        self._keys = {
            key_id: Principal(
                key_id=key_id,
                role=ROLE_NAME_TO_ROLE[RoleName(entry.get("role", "hr_viewer"))],
                tenant=entry.get("tenant", "default"),
            )
            for key_id, entry in keys.items()
        }

    def authenticate(self, raw_key: str | None) -> Principal:
        if not raw_key:
            raise ForbiddenError("Missing API key")

        for expected_key, principal in self._keys.items():
            if compare_digest(expected_key, raw_key):
                return principal
        raise ForbiddenError("Invalid API key")


def require_role(principal: Principal, minimum: Role) -> Principal:
    if principal.role < minimum:
        raise ForbiddenError(f"Role {principal.role.name} is below required {minimum.name}")
    return principal
