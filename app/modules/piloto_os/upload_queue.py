"""Single-instance upload admission shared by all Gunicorn workers.

SQLite lives beside the upload parts, not in the business database. Short write
transactions serialize admission; no transaction is held while a video travels.
The browser renews idle leases and server operations renew their own leases.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import sqlite3
import threading
import time

LIMIT = 4
LEASE_SECONDS = 120
QUEUE_MESSAGE = (
    'Seu vídeo está na posição {position} da fila. O envio começará automaticamente '
    'quando houver uma vaga. Você pode continuar usando o Sistema. Mantenha o Sistema aberto.'
)


class UploadQueue:
    def __init__(self, root):
        self.root = root
        self.path = os.path.join(root, 'video_admission.sqlite')

    def snapshot(self, history_limit=100):
        """Observe admission without creating storage, renewing leases or admitting work.

        Read only the current queue and a bounded tail of completed tickets. Close
        the short read transaction before reading metadata or the business DB.
        """
        if not os.path.isfile(self.path):
            return []
        conn = sqlite3.connect(Path(self.path).resolve().as_uri() + '?mode=ro',
                               uri=True, timeout=0.2)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute("""SELECT sequence, id, user_id, os_id, state, seen, job_id
                FROM tickets WHERE state IN ('waiting', 'active', 'processing')
                OR sequence IN (SELECT sequence FROM tickets
                    WHERE state NOT IN ('waiting', 'active', 'processing')
                    ORDER BY sequence DESC LIMIT ?)
                ORDER BY sequence""", (history_limit,)).fetchall()
            return [dict(row) for row in rows]
        except sqlite3.OperationalError as exc:
            # The upload worker may have just created the file, before its table.
            if 'no such table: tickets' in str(exc):
                return []
            raise
        finally:
            conn.close()

    @contextmanager
    def connection(self):
        os.makedirs(self.root, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute('PRAGMA busy_timeout = 15000')
            conn.execute('''CREATE TABLE IF NOT EXISTS tickets (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL, os_id INTEGER NOT NULL, client_id TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'waiting', seen REAL NOT NULL, job_id TEXT,
                UNIQUE(user_id, client_id))''')
            conn.execute('BEGIN IMMEDIATE')
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def find(self, user_id, client_id):
        with self.connection() as conn:
            row = conn.execute('SELECT * FROM tickets WHERE user_id=? AND client_id=?',
                               (user_id, client_id)).fetchone()
            return dict(row) if row else None

    def get(self, sid):
        with self.connection() as conn:
            row = conn.execute('SELECT * FROM tickets WHERE id=?', (sid,)).fetchone()
            return dict(row) if row else None

    def register(self, sid, user_id, os_id, client_id):
        with self.connection() as conn:
            # One pending file per OS. A retry must use the original local item.
            duplicate = conn.execute("SELECT id FROM tickets WHERE os_id=? AND state IN ('waiting','active','processing') AND seen>?",
                                     (os_id, time.time() - LEASE_SECONDS)).fetchone()
            if duplicate:
                raise ValueError('Já existe um vídeo pendente para esta OS. Acompanhe o envio antes de selecionar outro.')
            conn.execute('INSERT INTO tickets(id,user_id,os_id,client_id,seen) VALUES(?,?,?,?,?)',
                         (sid, user_id, os_id, client_id, time.time()))

    def touch(self, sid):
        with self.connection() as conn:
            conn.execute("UPDATE tickets SET seen=? WHERE id=? AND state IN ('active','processing')", (time.time(), sid))

    def finish(self, sid, state='success'):
        with self.connection() as conn:
            conn.execute('UPDATE tickets SET state=?,seen=? WHERE id=?', (state, time.time(), sid))

    def processing(self, sid, job_id):
        with self.connection() as conn:
            conn.execute("UPDATE tickets SET state='processing',job_id=?,seen=? WHERE id=?", (job_id, time.time(), sid))

    def poll(self, sid):
        now = time.time()
        with self.connection() as conn:
            # A vanished worker is never mistaken for success. Keep the browser's
            # source file and require an explicit retry of uncertain processing.
            conn.execute("UPDATE tickets SET state='error' WHERE state='processing' AND seen<?", (now - LEASE_SECONDS,))
            conn.execute("UPDATE tickets SET state='waiting' WHERE state='active' AND seen<?", (now - LEASE_SECONDS,))
            conn.execute("UPDATE tickets SET seen=? WHERE id=? AND state IN ('waiting','active')", (now, sid))
            active = conn.execute("SELECT COUNT(*) FROM tickets WHERE state IN ('active','processing')").fetchone()[0]
            free = max(0, LIMIT - active)
            # Disconnected waiting browsers do not reserve slots forever.
            ready = conn.execute("SELECT id FROM tickets WHERE state='waiting' AND seen>=? ORDER BY sequence LIMIT ?",
                                 (now - LEASE_SECONDS, free)).fetchall()
            for row in ready:
                conn.execute("UPDATE tickets SET state='active' WHERE id=?", (row['id'],))
            row = conn.execute('SELECT * FROM tickets WHERE id=?', (sid,)).fetchone()
            if not row:
                return None
            result = dict(row)
            result['position'] = 0
            if row['state'] == 'waiting':
                result['position'] = conn.execute("SELECT COUNT(*) FROM tickets WHERE state='waiting' AND seen>=? AND sequence<=?",
                                                  (now - LEASE_SECONDS, row['sequence'])).fetchone()[0]
            return result

    @contextmanager
    def operation(self, sid, blocking=False):
        """Serialize a session's chunks/finalization across processes and tabs."""
        path = os.path.join(self.root, 'video_operations')
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, sid + '.lock'), 'a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            except BlockingIOError:
                raise RuntimeError('video_upload_busy')
            stop = threading.Event()
            self.touch(sid)

            def heartbeat():
                while not stop.wait(20):
                    try:
                        self.touch(sid)
                    except (OSError, sqlite3.Error):
                        # The active operation still owns its lock; report via
                        # the next request if storage itself becomes unavailable.
                        pass

            worker = threading.Thread(target=heartbeat, daemon=True)
            worker.start()
            try:
                yield
            finally:
                stop.set()
                worker.join(timeout=1)
                self.touch(sid)
                fcntl.flock(handle, fcntl.LOCK_UN)
