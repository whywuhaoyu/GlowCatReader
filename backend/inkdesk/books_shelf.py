"""书籍归类、分组与本次操作的短时撤销。"""
import json
import time

from .store import dumps, now, uid


def check_order(current, requested):
    if len(requested) != len(current) or set(requested) != set(current):
        raise ValueError('列表已变化，请刷新后再排序')


def check_groups(store, db, ids):
    groups = store.meta(db, 'book_groups') or []
    if not set(ids).issubset(group['id'] for group in groups):
        raise ValueError('书籍分组不存在，请刷新后重试')


def group_membership(old, selected, action, source=None):
    if action == 'clear':
        return []
    if action == 'remove':
        return [key for key in old if key not in selected]
    if action == 'move':
        if source not in old:
            raise ValueError('书籍已不在原分组，请刷新后重试')
        old = [key for key in old if key != source]
    return [*old, *(key for key in selected if key not in old)]


class BookShelf:
    def __init__(self, books):
        self.books = books
        self.store = books.store
        self.materials = books.materials
        self.last_change = None

    def category_update(self, category_id, request):
        # 使用同一分类树校验父子关系、书籍域和同名冲突。仅改名时保留显示顺序。
        with self.store.lock:
            with self.store.transaction(request.generation) as db:
                self.materials.require_category(db, category_id, 'books')
                row = db.execute('SELECT parent_id,position FROM categories WHERE id=?', (category_id,)).fetchone()
                if 'position' not in request.model_fields_set:
                    request.position = row['position'] if row['parent_id'] == request.parent_id else db.execute(
                        "SELECT COALESCE(MAX(position),-1)+1 FROM categories WHERE domain='books' AND parent_id IS ?",
                        (request.parent_id,)).fetchone()[0]
            return self.materials.category_save(request, category_id, domain='books')

    def category_delete(self, category_id, generation):
        with self.store.transaction(generation) as db:
            self.materials.require_category(db, category_id, 'books')
            if db.execute("SELECT 1 FROM categories WHERE parent_id=?", (category_id,)).fetchone():
                raise ValueError('分类中还有子分类，请先移出子分类')
            if db.execute('SELECT 1 FROM books WHERE category_id=?', (category_id,)).fetchone():
                raise ValueError('分类中还有书籍（含回收站），请先移出书籍')
            db.execute("DELETE FROM categories WHERE id=? AND domain='books'", (category_id,))

    def category_reorder(self, request):
        with self.store.transaction(request.generation) as db:
            self.materials.require_category(db, request.parent_id, 'books')
            siblings = {row[0]: row[1] for row in db.execute(
                "SELECT id,position FROM categories WHERE domain='books' AND parent_id IS ?", (request.parent_id,))}
            check_order(siblings, request.ids)
            stamp = now()
            db.executemany('UPDATE categories SET position=?,updated_at=? WHERE id=?',
                           [(i, stamp, key) for i, key in enumerate(request.ids) if siblings[key] != i])
            return {'items': self.materials.categories(db, domain='books')}

    def group_reorder(self, request):
        with self.store.transaction(request.generation) as db:
            by_id = {group['id']: group for group in self.store.meta(db, 'book_groups') or []}
            check_order(by_id, request.ids)
            self.store.set_meta(db, 'book_groups', [by_id[key] for key in request.ids])
            return self.books.groups(db)

    def _check_target(self, db, request):
        action = request.action
        if action == 'category':
            if 'category_id' not in request.model_fields_set:
                raise ValueError('请选择目标分类或未分类')
            self.materials.require_category(db, request.category_id, 'books')
        if action == 'status' and not request.status:
            raise ValueError('请选择阅读状态')
        if action in ('add', 'remove', 'move') and not request.group_ids:
            raise ValueError('请选择目标分组')
        ids = list(dict.fromkeys(request.group_ids))
        if action == 'move':
            if not request.source_group_id or len(ids) != 1 or ids[0] == request.source_group_id:
                raise ValueError('请选择与原分组不同的目标分组')
            check_groups(self.store, db, [*ids, request.source_group_id])
        elif ids:
            check_groups(self.store, db, ids)
        return ids

    @staticmethod
    def _write(db, row, fields, stamp):
        data = json.loads(row['data'])
        if 'group_ids' in fields:
            data['group_ids'] = fields['group_ids']
        db.execute('UPDATE books SET category_id=?,status=?,data=?,updated_at=? WHERE id=?',
                   (fields.get('category_id', row['category_id']), fields.get('status', row['status']),
                    dumps(data), stamp, row['id']))

    def _response(self, db, rows, changed, token=None):
        return {'items': [self.books.item(self.books.row(db, row['id'])) for row in rows],
                'groups': self.books.groups(db)['items'], 'changed': changed, 'undo_token': token}

    def organize(self, request):
        # 事务提交成功后才公布撤销凭据，后续有效操作替代原凭据。
        with self.store.lock:
            with self.store.transaction(request.generation) as db:
                selected = self._check_target(db, request)
                rows = [self.books.row(db, key) for key in dict.fromkeys(request.book_ids)]
                changes, stamp = {}, now()
                for row in rows:
                    before, after = {}, {}
                    if request.action == 'category':
                        before['category_id'], after['category_id'] = row['category_id'], request.category_id
                    else:
                        if request.action == 'status':
                            before['status'], after['status'] = row['status'], request.status
                        if selected or request.action == 'clear':
                            old = json.loads(row['data']).get('group_ids', [])
                            before['group_ids'] = old
                            after['group_ids'] = group_membership(old, selected, request.action, request.source_group_id)
                    if before != after:
                        changes[row['id']] = before, after
                for row in rows:
                    if row['id'] in changes:
                        self._write(db, row, changes[row['id']][1], stamp)
                token = uid() if changes and request.action != 'status' else None
                response = self._response(db, rows, len(changes), token)
            if token:
                self.last_change = (token, request.generation, time.monotonic() + 10, changes)
            return response

    def undo(self, request):
        with self.store.lock:
            change = self.last_change
            if not change or change[0] != request.token or change[1] != request.generation or time.monotonic() > change[2]:
                raise ValueError('本次操作已过期或已撤销，请刷新书架')
            with self.store.transaction(request.generation) as db:
                rows = []
                for book_id, (before, after) in change[3].items():
                    row = self.books.row(db, book_id)
                    current = self.books.item(row)
                    if any(current[key] != value for key, value in after.items()):
                        raise ValueError('书籍归属已变化，无法撤销，请刷新书架')
                    if 'category_id' in before:
                        self.materials.require_category(db, before['category_id'], 'books')
                    rows.append(row)
                groups = {group for before, _ in change[3].values() for group in before.get('group_ids', [])}
                if groups:
                    check_groups(self.store, db, groups)
                stamp = now()
                for row in rows:
                    self._write(db, row, change[3][row['id']][0], stamp)
                response = self._response(db, rows, len(rows))
            self.last_change = None
            return response
