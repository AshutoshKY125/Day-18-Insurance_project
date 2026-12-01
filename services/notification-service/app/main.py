"""Application factory for notification-service (Flask).

Run locally:  .\\.venv\\Scripts\\python.exe -m flask --app app.main run --port 8008 --debug
"""

from flask import Flask

from app.api.v1.notifications import inbox_bp, internal_bp
from app.config import get_settings
from app.database import engine, init_session_cleanup
from insurewise_common.flask_support import build_health_blueprint, install_common
from insurewise_common.health import sqlalchemy_check
from insurewise_common.logging_setup import configure_logging


def create_app() -> Flask:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)
    app = Flask(__name__)
    app.json.sort_keys = False
    install_common(app)
    init_session_cleanup(app)
    app.register_blueprint(
        build_health_blueprint(settings.service_name, {"database": sqlalchemy_check(engine)})
    )
    app.register_blueprint(internal_bp)
    app.register_blueprint(inbox_bp)
    return app
