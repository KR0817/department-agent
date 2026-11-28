"""Local read-only recovery of expert work. Reading a snapshot never dispatches a call."""
import json
import sqlite3
import time
from contextlib import closing, contextmanager


class ExpertHistory:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as connection, connection:
            connection.execute('''CREATE TABLE IF NOT EXISTS expert_history (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, created REAL NOT NULL, record TEXT NOT NULL)''')
            connection.execute('DELETE FROM expert_history WHERE created < ?', (time.time() - 86400,))
            yield connection

    def save(self, owner, record):
        with self.connection() as connection:
            connection.execute('''INSERT INTO expert_history VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET record=excluded.record WHERE owner=excluded.owner''',
                (record['job_id'], owner, time.time(), json.dumps(record, ensure_ascii=False, allow_nan=False)))
            connection.execute('''DELETE FROM expert_history WHERE id IN
                (SELECT id FROM expert_history WHERE owner=? ORDER BY created DESC LIMIT -1 OFFSET 16)''', (owner,))

    def records(self, owner, identity=None):
        with self.connection() as connection:
            if identity is not None:
                rows = connection.execute('SELECT record FROM expert_history WHERE owner=? AND id=?', (owner, identity))
            else:
                rows = connection.execute('SELECT record FROM expert_history WHERE owner=? ORDER BY created DESC', (owner,))
            return [json.loads(row[0]) for row in rows]
