from fastapi import APIRouter

from backend.api.routes import (
    analytics,
    auth,
    chat,
    conversations,
    employees,
    health,
    policies,
    reports,
)

router = APIRouter()
for module in (health, auth, employees, analytics, policies, conversations, chat, reports):
    router.include_router(module.router)
