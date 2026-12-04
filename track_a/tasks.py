import hashlib
import json
from dataclasses import dataclass
from uuid import UUID, uuid4

from flask import Blueprint, g, request


TRANSITIONS = {
    "open": {"in_progress", "done", "cancelled"},
    "in_progress": {"done", "cancelled"},
    "done": set(),
    "cancelled": set(),
}
TERMINAL = {"done", "cancelled"}
TASK_FIELDS = {
    "id": "id",
    "incident_id": "incidentId",
    "title": "title",
    "assignee": "assignee",
    "status": "status",
    "version": "version",
    "created_by": "createdBy",
    "created_at": "createdAt",
    "archived_by": "archivedBy",
    "archived_at": "archivedAt",
}
HISTORY_FIELDS = {
    "old_status": "fromStatus",
    "new_status": "toStatus",
    "actor_id": "actorId",
    "actor_name": "actorName",
    "changed_at": "changedAt",
    "reason": "reason",
}


@dataclass(frozen=True)
class Actor:
    id: str
    name: str


class TaskError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def text_field(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise TaskError(400, "invalid_task_fields")
    return value.strip()


def api_row(row, fields):
    result = {json_key: row[sql_key] for sql_key, json_key in fields.items()}
    for key in ("createdAt", "archivedAt", "changedAt"):
        if result.get(key) is not None:
            result[key] = result[key].isoformat(timespec="microseconds") + "Z"
    return result


def find_task(cursor, incident_id, task_id, *, lock=False):
    query = "SELECT * FROM tasks WHERE incident_id = %s AND id = %s"
    cursor.execute(query + (" FOR UPDATE" if lock else ""), (incident_id, task_id))
    row = cursor.fetchone()
    if row is None:
        raise TaskError(404, "task_not_found")
    return row


class TaskService:
    def __init__(self, database, read_incident, *, lock_incident=None):
        self.database = database
        self.read_incident = read_incident
        self.lock_incident = lock_incident

    def require_incident(self, incident_id):
        incident = self.read_incident(incident_id)
        if incident is None:
            raise TaskError(404, "incident_not_found")
        return incident

    def parent_for_write(self, cursor, incident_id):
        if self.lock_incident is not None:
            return self.lock_incident(cursor, incident_id)
        return self.require_incident(incident_id)["status"]

    def list(self, incident_id, view):
        if view not in {"active", "archive"}:
            raise TaskError(400, "invalid_task_view")
        self.require_incident(incident_id)
        archived = "IS NOT NULL" if view == "archive" else "IS NULL"
        with self.database.cursor() as cursor:
            cursor.execute(
                f"SELECT * FROM tasks WHERE incident_id = %s AND archived_at {archived} "
                "ORDER BY created_at, id",
                (incident_id,),
            )
            return [api_row(row, TASK_FIELDS) for row in cursor.fetchall()]

    def detail(self, incident_id, task_id):
        self.require_incident(incident_id)
        with self.database.cursor() as cursor:
            task = api_row(find_task(cursor, incident_id, task_id), TASK_FIELDS)
            cursor.execute(
                "SELECT * FROM task_status_history WHERE task_id = %s ORDER BY changed_at, id",
                (task_id,),
            )
            task["history"] = [api_row(row, HISTORY_FIELDS) for row in cursor.fetchall()]
            return task

    def create(self, incident_id, actor, fields):
        if fields.keys() != {"requestId", "title", "assignee"}:
            raise TaskError(400, "invalid_task_fields")
        try:
            request_id = str(UUID(fields["requestId"]))
        except (ValueError, TypeError, AttributeError):
            raise TaskError(400, "invalid_task_request_id") from None
        title = text_field(fields["title"], 160)
        assignee = text_field(fields["assignee"], 100)
        create_hash = hashlib.sha256(json.dumps([title, assignee]).encode()).hexdigest()
        task_id = str(uuid4())

        with self.database.cursor(write=True) as cursor:
            state = self.parent_for_write(cursor, incident_id)
            if state not in {"new", "investigating"}:
                cursor.execute(
                    "SELECT * FROM tasks WHERE incident_id = %s AND request_id = %s",
                    (incident_id, request_id),
                )
                if cursor.fetchone() is None:
                    raise TaskError(409, "incident_unavailable_for_new_tasks")
            else:
                cursor.execute(
                    "INSERT INTO tasks (id, incident_id, request_id, create_hash, title, assignee, "
                    "created_by, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, UTC_TIMESTAMP(6)) "
                    "ON DUPLICATE KEY UPDATE id = id",
                    (task_id, incident_id, request_id, create_hash, title, assignee, actor.id),
                )
            cursor.execute(
                "SELECT * FROM tasks WHERE incident_id = %s AND request_id = %s FOR UPDATE",
                (incident_id, request_id),
            )
            row = cursor.fetchone()
            if row["create_hash"] != create_hash:
                raise TaskError(409, "request_id_conflict")
            return api_row(row, TASK_FIELDS), 201 if row["id"] == task_id else 200

    def update(self, incident_id, task_id, actor, fields):
        if (
            not fields.keys() <= {"version", "title", "assignee", "status", "reason"}
            or type(fields.get("version")) is not int
            or fields["version"] < 1
            or not {"title", "assignee", "status"} & fields.keys()
        ):
            raise TaskError(400, "invalid_task_fields")
        changes = {}
        for field, limit in (("title", 160), ("assignee", 100)):
            if field in fields:
                changes[field] = text_field(fields[field], limit)
        if "status" in fields:
            status = fields["status"]
            if not isinstance(status, str) or status not in TRANSITIONS:
                raise TaskError(400, "invalid_task_status")
            changes["status"] = status
        reason = None
        if changes.get("status") == "cancelled":
            reason = text_field(fields.get("reason"), 500)
        elif "reason" in fields:
            raise TaskError(400, "invalid_task_reason")

        with self.database.cursor(write=True) as cursor:
            self.parent_for_write(cursor, incident_id)
            task = find_task(cursor, incident_id, task_id, lock=True)
            if task["archived_at"] is not None:
                raise TaskError(409, "task_archived")
            if task["version"] != fields["version"]:
                raise TaskError(409, "task_version_conflict")
            previous = task["status"]
            new_status = changes.get("status", previous)
            if new_status != previous and new_status not in TRANSITIONS[previous]:
                raise TaskError(409, "task_status_conflict")
            if not any(task[key] != value for key, value in changes.items()):
                return api_row(task, TASK_FIELDS)
            task.update(changes)
            cursor.execute(
                "UPDATE tasks SET title = %s, assignee = %s, status = %s, version = version + 1 "
                "WHERE id = %s",
                (task["title"], task["assignee"], task["status"], task_id),
            )
            if previous != new_status:
                cursor.execute(
                    "INSERT INTO task_status_history "
                    "(task_id, old_status, new_status, actor_id, actor_name, reason, changed_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, UTC_TIMESTAMP(6))",
                    (task_id, previous, new_status, actor.id, actor.name, reason),
                )
            task["version"] += 1
            return api_row(task, TASK_FIELDS)

    def archive(self, incident_id, task_id, actor):
        with self.database.cursor(write=True) as cursor:
            self.parent_for_write(cursor, incident_id)
            task = find_task(cursor, incident_id, task_id, lock=True)
            if task["archived_at"] is not None:
                return
            if task["status"] not in TERMINAL:
                raise TaskError(409, "open_task_cannot_archive")
            cursor.execute(
                "UPDATE tasks SET archived_at = UTC_TIMESTAMP(6), archived_by = %s, "
                "version = version + 1 WHERE id = %s",
                (actor.id, task_id),
            )


def task_routes(service, authorize):
    routes = Blueprint("tasks", __name__, url_prefix="/incidents/<uuid:incident_id>/tasks")

    @routes.before_request
    def require_actor():
        g.actor = authorize()
        if g.actor is None:
            raise TaskError(403, "task_access_denied")

    @routes.errorhandler(TaskError)
    def task_error(error):
        return {"error": error.code}, error.status

    def json_fields():
        fields = request.get_json(silent=True)
        if not isinstance(fields, dict):
            raise TaskError(400, "invalid_task_fields")
        return fields

    @routes.get("")
    def list_tasks(incident_id):
        return {"items": service.list(str(incident_id), request.args.get("view", "active"))}

    @routes.post("")
    def create_task(incident_id):
        return service.create(str(incident_id), g.actor, json_fields())

    @routes.get("/<uuid:task_id>")
    def task_detail(incident_id, task_id):
        return service.detail(str(incident_id), str(task_id))

    @routes.patch("/<uuid:task_id>")
    def update_task(incident_id, task_id):
        return service.update(str(incident_id), str(task_id), g.actor, json_fields())

    @routes.delete("/<uuid:task_id>")
    def archive_task(incident_id, task_id):
        service.archive(str(incident_id), str(task_id), g.actor)
        return "", 204

    return routes
