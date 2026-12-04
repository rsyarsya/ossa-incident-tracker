import os
from contextlib import contextmanager

import pymysql


def connect():
    return pymysql.connect(
        host=os.environ["OSSA_DB_HOST"],
        port=int(os.environ.get("OSSA_DB_PORT", "3306")),
        database=os.environ["OSSA_DB_NAME"],
        user=os.environ["OSSA_DB_USER"],
        password=os.environ["OSSA_DB_PASSWORD"],
        ssl_ca=os.environ["OSSA_DB_CA"],
        ssl_verify_cert=True,
        ssl_verify_identity=True,
        connect_timeout=3,
        read_timeout=4,
        write_timeout=4,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )


class Database:
    @contextmanager
    def cursor(self, *, write=False):
        connection = connect()
        try:
            with connection.cursor() as cursor:
                yield cursor
            if write:
                connection.commit()
        finally:
            # MySQL rolls back any uncommitted transaction when this connection closes.
            connection.close()

    def check(self):
        with self.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()

    def insert_probe(self, probe_id, value):
        with self.cursor(write=True) as cursor:
            cursor.execute(
                "INSERT INTO connectivity_probe (id, value) VALUES (%s, %s)",
                (probe_id, value),
            )

    def get_probe(self, probe_id):
        with self.cursor() as cursor:
            cursor.execute("SELECT value FROM connectivity_probe WHERE id = %s", (probe_id,))
            row = cursor.fetchone()
        return row["value"] if row is not None else None
