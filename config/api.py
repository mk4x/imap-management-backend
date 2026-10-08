from ninja import NinjaAPI

from accounts.api import router as accounts_router
from issues.api import router as issues_router
from rooms.api import router as rooms_router

api = NinjaAPI(title="IMap Management API", version="1.0.0")

api.add_router("", accounts_router)
api.add_router("", rooms_router)
api.add_router("", issues_router)
