import os
from uuid import uuid4

from flask import Flask, abort, request
from pymysql import MySQLError

from .db import Database
from .incidents import IncidentService, TrackC, incident_routes
from .service_auth import AUTH_HEADER, verify_request
from .tasks import Actor, TaskError, TaskService, task_routes


def create_app(database=None, *, probe_enabled=None, task_service=None, task_actor=None,
               incident_service=None):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    if database is None:
        database = Database()
    if probe_enabled is None:
        probe_enabled = os.environ.get("OSSA_PROBE_ENABLED") == "1"

    integrated = task_service is None and os.environ.get("OSSA_TRACK_A_INTEGRATED") == "1"
    if integrated:
        gateway_key = os.environ["OSSA_TRACK_A_GATEWAY_KEY"]
        track_c = TrackC(os.environ["OSSA_API_URL"], os.environ["OSSA_TRACK_A_INCIDENT_KEY"])
        incident_service = IncidentService(database, track_c.read, track_c.mutate)
        task_service = TaskService(database, track_c.read, lock_incident=incident_service.guard_task)

        def task_actor():
            query = request.query_string.decode("ascii", errors="replace")
            path = request.path + ("?" + query if query else "")
            actor = verify_request(
                gateway_key, request.headers.get(AUTH_HEADER), request.method,
                path, request.get_data(),
            )
            return Actor(*actor) if actor else None

    if task_service is not None:
        if task_actor is None:
            raise ValueError("Task routes require an actor verifier")
        app.register_blueprint(task_routes(task_service, task_actor))
    if incident_service is not None:
        if task_actor is None:
            raise ValueError("Incident operations require an actor verifier")
        app.register_blueprint(incident_routes(incident_service, task_actor))

    @app.errorhandler(TaskError)
    def business_failure(error):
        return {"error": error.code}, error.status

    @app.errorhandler(MySQLError)
    def database_failure(error):
        app.logger.warning("MySQL operation failed (code %s)", error.args[0])
        return {"error": "database_unavailable"}, 503

    @app.get("/health/ready")
    def readiness():
        if integrated and task_actor() is None:
            raise TaskError(403, "task_access_denied")
        database.check()
        return {"status": "ready"}

    if probe_enabled:
        @app.post("/_probe")
        def write_probe():
            if request.remote_addr not in {"127.0.0.1", "::1"}:
                abort(404)
            body = request.get_json(silent=True)
            value = body.get("value") if isinstance(body, dict) else None
            if not isinstance(value, str) or not value.strip() or len(value) > 255:
                return {"error": "invalid_value"}, 400
            probe_id = str(uuid4())
            database.insert_probe(probe_id, value)
            return {"id": probe_id, "value": value}, 201

        @app.get("/_probe/<uuid:probe_id>")
        def read_probe(probe_id):
            if request.remote_addr not in {"127.0.0.1", "::1"}:
                abort(404)
            probe_id = str(probe_id)
            value = database.get_probe(probe_id)
            if value is None:
                return {"error": "probe_not_found"}, 404
            return {"id": probe_id, "value": value}

    return app
