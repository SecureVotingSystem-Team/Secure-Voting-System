from app.routes.auth import auth_bp
from app.routes.admin import admin_bp
from app.routes.voting import voting_bp


__all__ = [
    "auth_bp",
    "admin_bp",
    "voting_bp"
]