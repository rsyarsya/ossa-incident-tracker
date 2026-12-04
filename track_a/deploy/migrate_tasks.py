import os
from pathlib import Path

from track_a.db import Database


def main():
    if os.environ.get("OSSA_DB_USER") != "ossamigrate":
        raise SystemExit("Run the migration with the Track A migration account.")
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    with Database().cursor(write=True) as cursor:
        for name in ("002_tasks.sql", "003_incident_operations.sql"):
            for statement in (migrations / name).read_text(encoding="utf-8").split(";"):
                if statement.strip():
                    cursor.execute(statement)
        cursor.execute("GRANT SELECT, INSERT, UPDATE ON ossa_track_a.tasks TO 'ossa_runtime'@'%'")
        cursor.execute("GRANT SELECT, INSERT ON ossa_track_a.task_status_history TO 'ossa_runtime'@'%'")
        cursor.execute("GRANT SELECT, INSERT, UPDATE ON ossa_track_a.incident_operations TO 'ossa_runtime'@'%'")


if __name__ == "__main__":
    main()
