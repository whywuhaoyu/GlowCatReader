"""书库 API，复用受管原件与本机同源限制。"""
from fastapi import Query
from fastapi.responses import FileResponse, Response
from . import books_models as m
from . import material_models as categories


def register_routes(app, books):
    @app.get('/api/books/categories', response_model=list[categories.Category])
    def category_list():
        return books.categories()

    @app.post('/api/books/categories', response_model=categories.Category)
    def category_create(request: categories.CategoryCreate):
        return books.category_save(request)

    @app.post('/api/books/categories/reorder')
    def category_reorder(request: m.CategoryOrder):
        return books.shelf.category_reorder(request)

    @app.post('/api/books/categories/{category_id}/update', response_model=categories.Category)
    def category_update(category_id: str, request: categories.CategoryUpdate):
        return books.shelf.category_update(category_id, request)

    @app.post('/api/books/categories/{category_id}/delete')
    def category_delete(category_id: str, request: m.Write):
        books.shelf.category_delete(category_id, request.generation)
        return {'ok': True}

    @app.get('/api/books')
    def listing():
        return books.listing()

    @app.post('/api/books/notes')
    def note_selection(request: m.NoteSelection):
        return books.notes(request)

    @app.get('/api/books/trash')
    def trash():
        return books.listing(removed=True)

    @app.post('/api/books/remove')
    def remove(request: m.BookIds):
        return books.visibility(request, True)

    @app.post('/api/books/restore')
    def restore(request: m.BookIds):
        return books.visibility(request, False)

    @app.post('/api/books/scan')
    def scan(request: m.Scan):
        return books.scan(request.paths, request.max_depth)

    @app.post('/api/books/scan/start')
    def scan_start(request: m.ScanStart):
        return {'id': books.start_scan(request.generation, request.paths, request.max_depth)}

    @app.get('/api/books/scan/{job_id}')
    def scan_status(job_id: str):
        return books.scan_status(job_id)

    @app.post('/api/books/scan/{job_id}/cancel')
    def scan_cancel(job_id: str, request: m.Write):
        books.scan_cancel(job_id, request.generation)
        return {'ok': True}

    @app.post('/api/books/preview')
    def preview(request: m.Preview):
        return books.preview(request)

    @app.post('/api/books/import')
    def import_books(request: m.Import):
        return books.import_items(request)

    @app.post('/api/books/organize')
    def organize(request: m.Organize):
        return books.shelf.organize(request)

    @app.post('/api/books/organize/undo')
    def undo(request: m.OrganizeUndo):
        return books.shelf.undo(request)

    @app.post('/api/books/summary')
    def summary(request: m.BookIds):
        return books.summary(request)

    @app.post('/api/books/index/build')
    def build_index(request: m.IndexBuild):
        return books.index.start(request)

    @app.post('/api/books/index/control')
    def control_index(request: m.IndexControl):
        return books.index.control(request)

    @app.post('/api/books/index/query')
    def query_index(request: m.IndexQuery):
        return books.index.search(request)

    @app.post('/api/books/almanac')
    def almanac(request: m.Almanac):
        from .reading_journal import almanac
        return almanac(books.store, request)

    @app.post('/api/books/{book_id}/journey')
    def journey(book_id: str, request: m.Write):
        from .reading_journal import journey
        return journey(books.store, book_id, request.generation)

    @app.post('/api/books/{book_id}/journey/start')
    def start_journey(book_id: str, request: m.JournalEntry):
        from .reading_journal import start
        return start(books.store, book_id, request)

    @app.post('/api/books/notebook')
    def notebook(request: m.Notebook):
        from .book_index import notebook_items
        return notebook_items(books.store, request)

    @app.post('/api/books/health')
    def health(request: m.BookIds):
        return books.health(request)

    @app.post('/api/books/metadata/preview')
    def metadata_preview(request: m.BookIds):
        return books.metadata_preview(request)

    @app.post('/api/books/metadata/apply')
    def metadata_apply(request: m.MetadataApply):
        return books.metadata_apply(request)

    @app.get('/api/books/fonts')
    def fonts():
        return books.fonts()

    @app.post('/api/books/fonts')
    def font_import(request: m.Font):
        return books.font_import(request.generation, request.path)

    @app.get('/api/books/fonts/{font_id}/file')
    def font_file(font_id: str):
        return FileResponse(books.font_file(font_id), headers={'Cache-Control': 'no-store'})

    @app.get('/api/books/interface-font')
    def interface_font():
        return books.interface_font()

    @app.post('/api/books/interface-font')
    def set_interface_font(request: m.InterfaceFont):
        return books.save_interface_font(request)

    @app.get('/api/books/settings')
    def settings(book_id: str | None = None):
        return books.settings(book_id)

    @app.post('/api/books/settings')
    def save_settings(request: m.Settings):
        return books.save_settings(request)

    @app.get('/api/books/groups')
    def groups():
        return books.groups()

    @app.post('/api/books/groups')
    def group_create(request: m.GroupWrite):
        return books.group_write(None, request)

    @app.post('/api/books/groups/reorder')
    def group_reorder(request: m.GroupOrder):
        return books.shelf.group_reorder(request)

    @app.post('/api/books/groups/members')
    def groups_members(request: m.GroupBatchMembers):
        return books.groups_members(request)

    @app.post('/api/books/groups/{group_id}/update')
    def group_update(group_id: str, request: m.GroupWrite):
        return books.group_write(group_id, request)

    @app.post('/api/books/groups/{group_id}/delete')
    def group_delete(group_id: str, request: m.Write):
        books.group_delete(group_id, request.generation)
        return {'ok': True}

    @app.post('/api/books/groups/{group_id}/members')
    def group_members(group_id: str, request: m.GroupMembers):
        return books.group_members(group_id, request)

    @app.get('/api/books/{book_id}')
    def detail(book_id: str):
        return books.detail(book_id)

    @app.post('/api/books/{book_id}/open')
    def opened(book_id: str, request: m.Write):
        return books.opened(book_id, request.generation)

    @app.get('/api/books/{book_id}/file')
    def file(book_id: str):
        path = books.file(book_id)
        if path.suffix.lower() != '.pdf':
            raise ValueError('当前书籍不是 PDF')
        return FileResponse(path, media_type='application/pdf', headers={'Cache-Control': 'no-store'})

    @app.post('/api/books/{book_id}/cover')
    def cover_import(book_id: str, request: m.Cover):
        return books.cover_import(book_id, request.generation, request.path,
                                  request.sha256, request.expected_cover_sha256)

    @app.post('/api/books/{book_id}/cover/preview')
    def cover_preview(book_id: str, request: m.Cover, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        return books.cover_preview(book_id, request.generation, request.path)

    @app.get('/api/books/{book_id}/embedded-cover')
    def embedded_cover(book_id: str):
        content, media_type = books.embedded_cover(book_id)
        return Response(content, media_type=media_type, headers={'Cache-Control': 'no-store'})

    @app.get('/api/books/{book_id}/cover')
    def cover_file(book_id: str):
        path, media_type = books.cover_file(book_id)
        return FileResponse(path, media_type=media_type, headers={'Cache-Control': 'no-store',
                            'X-Content-Type-Options': 'nosniff'})

    @app.post('/api/books/{book_id}/cover/restore')
    def restore_cover(book_id: str, request: m.RestoreCover):
        return books.restore_cover(book_id, request)

    @app.post('/api/books/{book_id}/cover/reset')
    def cover_reset(book_id: str, request: m.Write):
        return books.cover_reset(book_id, request.generation)

    @app.get('/api/books/{book_id}/chapters/{index}')
    def chapter(book_id: str, index: int):
        return books.chapter(book_id, index)

    @app.get('/api/books/{book_id}/resources')
    def resource(book_id: str, name: str = Query(min_length=1, max_length=2048)):
        content, content_type = books.resource(book_id, name)
        return Response(content, media_type=content_type, headers={'Cache-Control': 'no-store',
                        'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/books/{book_id}/search')
    def search(book_id: str, q: str = Query(min_length=1, max_length=500)):
        return books.search(book_id, q)

    @app.post('/api/books/{book_id}/search/start')
    def search_start(book_id: str, request: m.SearchStart):
        return {'id': books.start_search(book_id, request.generation, request.query)}

    @app.get('/api/books/{book_id}/search/{job_id}')
    def search_status(book_id: str, job_id: str):
        return books.search_status(book_id, job_id)

    @app.post('/api/books/{book_id}/search/{job_id}/cancel')
    def search_cancel(book_id: str, job_id: str, request: m.Write):
        books.search_cancel(book_id, job_id, request.generation)
        return {'ok': True}

    @app.get('/api/books/{book_id}/sessions')
    def sessions(book_id: str):
        return books.sessions(book_id)

    @app.post('/api/books/{book_id}/state')
    def state(book_id: str, request: m.LocalState):
        return books.save_state(book_id, request)

    @app.post('/api/books/{book_id}/update')
    def update(book_id: str, request: m.Update):
        return books.update(book_id, request)

    @app.post('/api/books/{book_id}/bookmarks')
    def bookmark(book_id: str, request: m.LocalBookmark):
        return books.add_mark(book_id, request, 'bookmark')

    @app.post('/api/books/{book_id}/bookmarks/{mark_id}/delete')
    def bookmark_delete(book_id: str, mark_id: str, request: m.Write):
        books.delete_mark(book_id, mark_id, request.generation, 'bookmark')
        return {'ok': True}

    @app.post('/api/books/{book_id}/annotations')
    def annotation(book_id: str, request: m.LocalAnnotation):
        return books.add_mark(book_id, request, 'annotation')

    @app.post('/api/books/{book_id}/annotations/{mark_id}/edit')
    def annotation_edit(book_id: str, mark_id: str, request: m.AnnotationEdit | m.PdfAnchorEdit):
        return books.edit_annotation(book_id, mark_id, request)

    @app.post('/api/books/{book_id}/annotations/{mark_id}/delete')
    def annotation_delete(book_id: str, mark_id: str, request: m.Write):
        books.delete_mark(book_id, mark_id, request.generation, 'annotation')
        return {'ok': True}
