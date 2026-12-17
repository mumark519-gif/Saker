from fastapi import APIRouter

from app.api.admin import router as admin_router
from app.api.agents import router as agents_router
from app.api.artifacts import router as artifacts_router
from app.api.auth import router as auth_router
from app.api.auth_security import router as auth_security_router
from app.api.automations import router as automations_router
from app.api.billing import router as billing_router
from app.api.browser import router as browser_router
from app.api.capabilities import router as capabilities_router
from app.api.care import router as care_router
from app.api.chat import router as chat_router
from app.api.chrome import router as chrome_router
from app.api.commercial import router as commercial_router
from app.api.connectors import router as connectors_router
from app.api.documents import router as documents_router
from app.api.evaluation import router as evaluation_router
from app.api.help import router as help_router
from app.api.intelligence import router as intelligence_router
from app.api.memory import router as memory_router
from app.api.models import router as models_router
from app.api.multimodal import router as multimodal_router
from app.api.notifications import router as notifications_router
from app.api.pages import router as pages_router
from app.api.platform_search import router as platform_search_router
from app.api.plugins import router as plugins_router
from app.api.preferences import router as preferences_router
from app.api.projects import router as projects_router
from app.api.push import router as push_router
from app.api.research import router as research_router
from app.api.security import router as security_router
from app.api.skills import router as skills_router
from app.api.slack import router as slack_router
from app.api.system import router as system_router
from app.api.tasks import router as tasks_router
from app.api.work import router as work_router

router = APIRouter(prefix="/v1")
router.include_router(platform_search_router)
router.include_router(push_router)  # before notifications, whose /{identity} routes would catch /push
router.include_router(notifications_router)
router.include_router(pages_router)
router.include_router(chrome_router)
router.include_router(slack_router)
for r in [
    admin_router,
    auth_router,
    chat_router,
    agents_router,
    research_router,
    documents_router,
    memory_router,
    capabilities_router,
    commercial_router,
    projects_router,
    tasks_router,
    billing_router,
    auth_security_router,
    artifacts_router,
    intelligence_router,
    multimodal_router,
    plugins_router,
    security_router,
    evaluation_router,
    system_router,
    connectors_router,
    skills_router,
    automations_router,
    models_router,
    help_router,
    browser_router,
    care_router,  # before work_router: /work/care/... must not be read as a work job
    work_router,
    preferences_router,
]:
    router.include_router(r)

# Texts and WhatsApp settings (app/api/push.py).
from app.api.push import phone_router  # noqa: E402

router.include_router(phone_router)
