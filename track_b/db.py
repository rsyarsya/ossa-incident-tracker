import os
from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor


INSERT_INCIDENT = """
    INSERT INTO incidents
        (id, title, description, department, category, severity, status, assignee, createdAt, updatedAt)
    VALUES
        (%(id)s, %(title)s, %(description)s, %(department)s, %(category)s,
         %(severity)s, %(status)s, %(assignee)s, %(createdAt)s, %(updatedAt)s)
"""


@contextmanager
def transaction():
    connection = pymysql.connect(
        host=os.environ["OSSA_DB_HOST"], database=os.environ["OSSA_DB_NAME"],
        user=os.environ["OSSA_DB_USER"], password=os.environ["OSSA_DB_PASSWORD"],
        charset="utf8mb4", cursorclass=DictCursor, connect_timeout=5,
        read_timeout=10, write_timeout=10,
    )
    try:
        with connection.cursor() as cursor:
            yield cursor
        connection.commit()
    finally:
        connection.close()  # MySQL rolls back an uncommitted transaction.
