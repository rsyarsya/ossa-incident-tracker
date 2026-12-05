"""Initialize the B1 table and add missing samples without reverting later triage."""
import json
from pathlib import Path

from track_b.db import INSERT_INCIDENT, transaction


def main():
    root = Path(__file__).resolve().parents[1]
    with transaction() as cursor:
        cursor.execute((root / "track_b/schema.sql").read_text(encoding="utf-8"))
        for path in sorted((root / "samples").glob("*.json")):
            incident = json.loads(path.read_text(encoding="utf-8"))
            cursor.execute(INSERT_INCIDENT + " ON DUPLICATE KEY UPDATE id = incidents.id", incident)


if __name__ == "__main__":
    main()
