from ninja import NinjaAPI

from issues.api import router as issues_router
from rooms.api import router as rooms_router

api = NinjaAPI(title="IMap Management API", version="1.0.0")

api.add_router("", rooms_router)
api.add_router("", issues_router)
