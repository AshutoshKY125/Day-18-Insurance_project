"""Application factory for vehicle-status-service (Flask).

Run locally:   .\\.venv\\Scripts\\python.exe -m flask --app app.main run --port 8004 --debug
(Flask's CLI finds the function named ``create_app`` in ``app.main`` automatically.)
Production (Docker, Phase 8): gunicorn "app.main:create_app()"
"""

from flask import Flask

from app.api.v1.vehicles import bp as vehicles_bp
from app.config import get_settings
from app.database import engine, init_session_cleanup
from insurewise_common.flask_support import build_health_blueprint, install_common
from insurewise_common.health import sqlalchemy_check
from insurewise_common.logging_setup import configure_logging


def create_app() -> Flask:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)

    app = Flask(__name__)
    app.json.sort_keys = False  # keep fields in the order the schema declares them

    install_common(app)  # request IDs, access log, error envelope (insurewise_common)
    init_session_cleanup(app)
    app.register_blueprint(
        build_health_blueprint(settings.service_name, {"database": sqlalchemy_check(engine)})
    )
    app.register_blueprint(vehicles_bp)
    return app
