import pytest
from backend.core.errors import ForbiddenError
from backend.core.security import APIKeyManager, Principal, Role, require_role


def test_authenticate_valid_key() -> None:
    manager = APIKeyManager({"secret": {"role": "hr_analyst", "tenant": "acme"}})
    principal = manager.authenticate("secret")
    assert principal == Principal(key_id="secret", role=Role.HR_ANALYST, tenant="acme")


def test_authenticate_invalid_key() -> None:
    manager = APIKeyManager({"secret": {"role": "hr_viewer"}})
    with pytest.raises(ForbiddenError):
        manager.authenticate("wrong")


def test_role_hierarchy() -> None:
    viewer = Principal(key_id="v", role=Role.HR_VIEWER, tenant="default")
    assert require_role(viewer, Role.HR_VIEWER) == viewer
    with pytest.raises(ForbiddenError):
        require_role(viewer, Role.HR_ADMIN)
