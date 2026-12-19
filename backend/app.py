"""Flask application factory for the Shpres backend."""

from flask import Flask, jsonify
from flask_cors import CORS

try:
    from backend.config import Config, get_config
    from backend.routes.dispatch_routes import dispatch_bp
    from backend.routes.forecast_routes import forecast_bp
    from backend.routes.hotspots_routes import hotspots_bp
    from backend.routes.priority_routes import priority_bp
    from backend.routes.reports_routes import reports_bp
    from backend.routes.resources_routes import resources_bp
    from backend.routes.weather_routes import weather_bp
except ImportError:
    from config import Config, get_config
    from routes.dispatch_routes import dispatch_bp
    from routes.forecast_routes import forecast_bp
    from routes.hotspots_routes import hotspots_bp
    from routes.priority_routes import priority_bp
    from routes.reports_routes import reports_bp
    from routes.resources_routes import resources_bp
    from routes.weather_routes import weather_bp


def register_error_handlers(app: Flask) -> None:
    """Register JSON error handlers for common HTTP errors."""

    @app.errorhandler(404)
    def handle_not_found(_error):
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Not Found",
                    "message": "The requested resource was not found.",
                }
            ),
            404,
        )

    @app.errorhandler(405)
    def handle_method_not_allowed(_error):
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Method Not Allowed",
                    "message": "The HTTP method is not allowed for this endpoint.",
                }
            ),
            405,
        )

    @app.errorhandler(500)
    def handle_internal_error(_error):
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Internal Server Error",
                    "message": "An unexpected internal server error occurred.",
                }
            ),
            500,
        )


def register_routes(app: Flask) -> None:
    """Register core API routes."""

    @app.get("/api/health")
    def health_check():
        return (
            jsonify(
                {
                    "status": "success",
                    "project": "Shpres",
                    "message": "Backend is running",
                }
            ),
            200,
        )


def create_app(config_class: type[Config] | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    resolved_config = config_class or get_config()
    app.config.from_object(resolved_config)

    CORS(app, resources={r"/*": {"origins": app.config["CORS_ORIGINS"]}})
    register_routes(app)
    app.register_blueprint(weather_bp)
    app.register_blueprint(hotspots_bp)
    app.register_blueprint(forecast_bp)
    app.register_blueprint(priority_bp)
    app.register_blueprint(resources_bp)
    app.register_blueprint(dispatch_bp)
    app.register_blueprint(reports_bp)
    register_error_handlers(app)

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
    )
