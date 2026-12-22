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
STOP_STATES = {'cancelling', 'cancelled'}
STOP_MESSAGE = 'Envio interrompido pelo painel Dev. O vídeo não será reenviado automaticamente.'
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
                FROM tickets WHERE state IN ('waiting', 'active', 'processing', 'cancelling')
                OR sequence IN (SELECT sequence FROM tickets
                    WHERE state NOT IN ('waiting', 'active', 'processing', 'cancelling')
                    ORDER BY seen DESC, sequence DESC LIMIT ?)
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
            duplicate = conn.execute("""SELECT id FROM tickets WHERE os_id=? AND (state IN ('processing','cancelling')
                OR (state IN ('waiting','active') AND seen>?))""",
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
            # A late response from a worker must never undo an accepted stop.
            conn.execute("""UPDATE tickets SET state=?,seen=? WHERE id=?
                AND state IN ('waiting','active','processing')""", (state, time.time(), sid))

    def request_stop(self, sid):
        """Persist the signal across workers/restarts even while a transfer owns the session lock."""
        with self.connection() as conn:
            conn.execute("""UPDATE tickets SET state='cancelling',seen=? WHERE id=?
                AND state IN ('waiting','active','processing')""", (time.time(), sid))
            return conn.execute('SELECT state FROM tickets WHERE id=?', (sid,)).fetchone()['state']

    def finish_stop(self, sid):
        with self.connection() as conn:
            conn.execute("UPDATE tickets SET state='cancelled',seen=? WHERE id=? AND state='cancelling'",
                         (time.time(), sid))

    def stop_requested(self, sid):
        # A read-only checkpoint between chunks. Do not poll, renew or compete
        # for the SQLite write lock on every megabyte of a long transfer.
        conn = sqlite3.connect(Path(self.path).resolve().as_uri() + '?mode=ro', uri=True)
        try:
            row = conn.execute('SELECT state FROM tickets WHERE id=?', (sid,)).fetchone()
            return bool(row and row[0] in STOP_STATES)
        finally:
            conn.close()

    def processing(self, sid, job_id):
        with self.connection() as conn:
            # If stop raced with assembly, remember the job for cleanup only.
            conn.execute("""UPDATE tickets SET
                state=CASE WHEN state='cancelling' THEN state ELSE 'processing' END, job_id=?,seen=?
                WHERE id=? AND state IN ('waiting','active','cancelling')""", (job_id, time.time(), sid))

    def take_over(self, sid, user_id, client_id):
        with self.connection() as conn:
            ticket = conn.execute('SELECT * FROM tickets WHERE id=?', (sid,)).fetchone()
            if not ticket or ticket['job_id'] or ticket['state'] not in {'active', 'waiting'}:
                return False
            if ticket['user_id'] == user_id and ticket['client_id'] == client_id:
                return True
            recent = time.time() - LEASE_SECONDS
            if ticket['seen'] >= recent:
                return False
            concurrent = conn.execute("""SELECT 1 FROM tickets WHERE id<>? AND (
                (user_id=? AND client_id=?) OR
                (os_id=? AND (state IN ('processing','cancelling') OR (state IN ('active','waiting') AND seen>=?)))
                ) LIMIT 1""", (sid, user_id, client_id, ticket['os_id'], recent)).fetchone()
            if concurrent:
                return False
            conn.execute("UPDATE tickets SET user_id=?, client_id=?, state='waiting', seen=? WHERE id=?",
                         (user_id, client_id, time.time(), sid))
            return True

    def poll(self, sid, *, user_id=None):
        now = time.time()
        with self.connection() as conn:
            if user_id is not None:
                owner = conn.execute('SELECT user_id FROM tickets WHERE id=?', (sid,)).fetchone()
                if owner is None:
                    return None
                if owner['user_id'] != user_id:
                    raise PermissionError('video_upload_owner')
            # A processing ticket owns a slot until the worker (or recovery)
            # records an outcome. Its heartbeat is for visibility only.
            conn.execute("UPDATE tickets SET state='waiting' WHERE state='active' AND seen<?", (now - LEASE_SECONDS,))
            conn.execute("UPDATE tickets SET seen=? WHERE id=? AND state IN ('waiting','active')", (now, sid))
            active = conn.execute("SELECT COUNT(*) FROM tickets WHERE state IN ('active','processing','cancelling')").fetchone()[0]
            free = max(0, LIMIT - active)
            # One receiving video per account. Skybox processing can overlap
            # with the next receipt, within the global limit.
            if free:
                conn.execute("""UPDATE tickets SET state='active' WHERE sequence IN (
                    SELECT MIN(sequence) FROM tickets
                    WHERE state='waiting' AND seen>=? AND user_id NOT IN (
                        SELECT user_id FROM tickets WHERE state='active'
                    )
                    GROUP BY user_id ORDER BY MIN(sequence) LIMIT ?
                )""", (now - LEASE_SECONDS, free))
            row = conn.execute('SELECT * FROM tickets WHERE id=?', (sid,)).fetchone()
            if not row:
                return None
            result = dict(row)
            result['position'] = 0
            if row['state'] == 'waiting':
                result['position'] = conn.execute("SELECT COUNT(*) FROM tickets WHERE state='waiting' AND seen>=? AND sequence<=?",
                                                  (now - LEASE_SECONDS, row['sequence'])).fetchone()[0]
                result['waiting_for_own_upload'] = conn.execute(
                    "SELECT 1 FROM tickets WHERE user_id=? AND state='active' LIMIT 1", (row['user_id'],),
                ).fetchone() is not None
            return result

    def operation_in_progress(self, sid):
        """Check whether another request is still writing this session."""
        try:
            with open(os.path.join(self.root, 'video_operations', sid + '.lock'), 'rb') as handle:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
                return False
        except FileNotFoundError:
            return False
        except BlockingIOError:
            return True

    @contextmanager
    def operation(self, sid, blocking=False, *, renew=True):
        """Serialize a session's chunks/finalization across processes and tabs."""
        path = os.path.join(self.root, 'video_operations')
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, sid + '.lock'), 'a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            except BlockingIOError:
                raise RuntimeError('video_upload_busy')
            if not renew:
                yield
                return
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
