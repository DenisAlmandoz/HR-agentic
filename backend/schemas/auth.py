from pydantic import BaseModel, ConfigDict

from backend.core.security import RoleName


class Me(BaseModel):
    model_config = ConfigDict(frozen=True)

    key_id: str
    role: RoleName
    tenant: str
