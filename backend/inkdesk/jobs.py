"""本机后台任务。仅管理自己创建的线程和子进程。"""
import json
import logging
import threading
from .store import dumps, now, uid


class Cancelled(Exception):
    pass


class JobContext:
    def __init__(self, manager, job_id, generation, cancel):
        self.manager, self.id, self.generation, self.cancel = manager, job_id, generation, cancel
        self.cancel_hook = None
        self.kind = None

    def check(self):
        if self.cancel.is_set():
            raise Cancelled('任务已暂停，可继续处理')

    def update(self, **fields):
        self.check()
        with self.manager.store.transaction(self.generation) as db:
            row = db.execute('SELECT data FROM jobs WHERE id=?', (self.id,)).fetchone()
            data = json.loads(row[0])
            data.update(fields)
            db.execute('UPDATE jobs SET data=? WHERE id=?', (dumps(data), self.id))


class Jobs:
    def __init__(self, store):
        self.store = store
        self.running = {}
        self.lock = threading.RLock()
        self.heavy = threading.Lock()
        self.suspended = False
        self.before_cancel_all = None

    def create(self, kind, payload, action):
        with self.lock:
            if self.suspended:
                raise ValueError('正在停止后台任务，请稍后再试')
            return self._create(kind, payload, action)

    def _create(self, kind, payload, action):
        job_id = uid()
        with self.store.transaction() as db:
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (job_id, kind, 'queued', dumps(payload), now()))
        self.resume(job_id, action)
        return job_id

    def resume(self, job_id, action, payload_update=None):
        with self.lock:
            if self.suspended:
                raise ValueError('正在停止后台任务，请稍后再试')
            if job_id in self.running:
                raise ValueError('任务已在运行')
            generation = self.store.generation()
            context = JobContext(self, job_id, generation, threading.Event())
            thread = threading.Thread(target=self._work, args=(context, action), daemon=True, name='InkDesk-' + job_id[:8])
            with self.store.transaction(generation) as db:
                row = db.execute('SELECT kind,data FROM jobs WHERE id=?', (job_id,)).fetchone()
                if not row:
                    raise ValueError('任务不存在')
                context.kind = row['kind']
                if payload_update:
                    data = json.loads(row['data'])
                    data.update(payload_update)
                    db.execute('UPDATE jobs SET data=? WHERE id=?', (dumps(data), job_id))
                db.execute("UPDATE jobs SET status='queued' WHERE id=?", (job_id,))
            self.running[job_id] = (thread, context)
            thread.start()

    def _work(self, context, action):
        status, message = 'done', ''
        try:
            # 排队等待可取消；普通答题不进入重任务锁。
            while not self.heavy.acquire(timeout=.2):
                context.check()
            try:
                context.check()
                with self.store.transaction(context.generation) as db:
                    db.execute("UPDATE jobs SET status='running' WHERE id=?", (context.id,))
                    data = json.loads(db.execute('SELECT data FROM jobs WHERE id=?', (context.id,)).fetchone()[0])
                action(context, data)
                context.check()
            finally:
                self.heavy.release()
        except Cancelled as error:
            status, message = 'paused', str(error)
        except Exception as error:
            status, message = ('paused', '任务已暂停') if context.cancel.is_set() else ('failed', str(error))
            if not context.cancel.is_set():
                logging.exception('本机任务失败 %s', context.id)
        finally:
            try:
                with self.store.transaction(context.generation) as db:
                    row = db.execute('SELECT data FROM jobs WHERE id=?', (context.id,)).fetchone()
                    if row:
                        data = json.loads(row[0])
                        data['message'] = message or data.get('message', '已完成')
                        db.execute('UPDATE jobs SET status=?,data=? WHERE id=?', (status, dumps(data), context.id))
            except ValueError:
                pass  # 恢复已切换数据代次，禁止回写旧任务。
            with self.lock:
                self.running.pop(context.id, None)

    def cancel(self, job_id):
        with self.lock:
            item = self.running.get(job_id)
            if item:
                item[1].cancel.set()
                hook = item[1].cancel_hook
            else:
                hook = None
        if hook:
            try:
                hook()
            except Exception:
                pass  # 取消标记仍生效，后台线程退出时释放连接。

    def cancel_kinds(self, kinds):
        """只标记指定任务；调用者在锁外关闭连接和等待线程。"""
        with self.lock:
            items = [item for item in self.running.values() if item[1].kind in kinds]
            for _, context in items:
                context.cancel.set()
            return items

    def cancel_all(self):
        if self.before_cancel_all:
            self.before_cancel_all()
        with self.lock:
            items = list(self.running.items())
        for key, _ in items:
            self.cancel(key)
        for _, (thread, _) in items:
            thread.join(timeout=12)
        if any(thread.is_alive() for _, (thread, _) in items):
            raise ValueError('后台任务尚在停止，请稍后重试；当前数据未恢复、未丢失')

    def list(self):
        with self.store.transaction() as db:
            rows = [dict(row, data=json.loads(row['data'])) for row in db.execute("SELECT * FROM jobs WHERE kind NOT IN ('import_batch','import_commit') ORDER BY created_at DESC")]
            for row in rows:
                if row['kind'] == 'import':
                    row['data'] = {key: value for key, value in row['data'].items() if key not in ('pending', 'mapping', 'path')}
            return rows
