"""统一工作台接口，写入继续使用现有同源限制及数据代次。"""
from fastapi import Query, Response
from fastapi.responses import FileResponse, StreamingResponse
from . import workbench_models as m
from .material_models import MaterialItem, Write
from .store import uid


def register_routes(app, workbench):
    from .writing_routes import register_routes as register_writing_routes
    register_writing_routes(app, workbench)
    @app.get('/api/workbench/recent', response_model=m.Recent)
    def recent():
        return workbench.recent()

    @app.get('/api/workbench/materials/{material_id}/reading', response_model=m.Reading)
    def reading(material_id: str):
        return workbench.reading(material_id)

    @app.get('/api/workbench/materials/{material_id}/source-integrity', response_model=m.SourceIntegrity)
    def material_source_integrity(material_id: str, version: str = Query(min_length=1, max_length=64)):
        return workbench.material_source_integrity(material_id, version)

    @app.post('/api/workbench/materials/{material_id}/reading', response_model=m.ReadingState)
    def reading_save(material_id: str, request: m.ReadingWrite):
        return workbench.save_reading(material_id, request)

    @app.post('/api/workbench/materials/{material_id}/annotations', response_model=m.Annotation)
    def annotation(material_id: str, request: m.AnnotationWrite):
        return workbench.annotate(material_id, request)

    @app.get('/api/workbench/materials/{material_id}/notes', response_model=list[MaterialItem])
    def notes(material_id: str):
        return workbench.notes(material_id)

    @app.post('/api/workbench/materials/{material_id}/notes', response_model=m.NoteSaved)
    def save_note(material_id: str, request: m.NoteSave):
        return workbench.save_note(material_id, request)

    @app.get('/api/workbench/notes/{note_id}/export')
    def export_note(note_id: str):
        path, filename = workbench.export_note(note_id)
        return FileResponse(path, filename=filename, media_type='text/markdown; charset=utf-8',
                            headers={'Cache-Control': 'no-store'})

    @app.get('/api/workbench/assistant/status', response_model=m.AssistantStatus)
    def assistant_status():
        return workbench.bridge.status()

    @app.get('/api/workbench/assistant/config', response_model=m.AssistantConfig)
    def assistant_config():
        return workbench.bridge.config()

    @app.post('/api/workbench/assistant/config', response_model=m.AssistantConfig)
    def assistant_config_save(request: m.AssistantConfigWrite):
        return workbench.bridge.save_config(request)

    @app.post('/api/workbench/assistant/key', response_model=m.AssistantConfig)
    def assistant_key_save(request: m.AssistantKeyWrite):
        with workbench.bridge.lock, workbench.store.transaction(request.generation) as db:
            config = workbench.store.meta(db, 'reading_assistant_config') or {}
            request.check_revision(config)
            workbench.bridge.credentials.write(request.key.get_secret_value())
            config.pop('key_pending', None)
            config['revision'] = uid()
            workbench.store.set_meta(db, 'reading_assistant_config', config)
            workbench.store.set_meta(db, 'reading_assistant_consent', '')
        return workbench.bridge.config()

    @app.post('/api/workbench/assistant/key/delete', response_model=m.AssistantConfig)
    def assistant_key_delete(request: m.AssistantRevision):
        with workbench.bridge.lock, workbench.store.transaction(request.generation) as db:
            config = workbench.store.meta(db, 'reading_assistant_config') or {}
            request.check_revision(config)
            workbench.bridge.credentials.delete()
            config.pop('key_pending', None)
            config['revision'] = uid()
            workbench.store.set_meta(db, 'reading_assistant_config', config)
            workbench.store.set_meta(db, 'reading_assistant_consent', '')
        return workbench.bridge.config()

    @app.get('/api/workbench/knowledge-bases', response_model=list[m.KnowledgeBase])
    def knowledge_bases():
        return workbench.knowledge_bases()

    @app.post('/api/workbench/assistant/connect', response_model=m.AssistantStatus)
    def connect(request: Write):
        return workbench.bridge.connect(request.generation)

    @app.post('/api/workbench/assistant/disconnect', response_model=m.AssistantStatus)
    def disconnect(request: Write):
        with workbench.store.transaction(request.generation):
            pass
        workbench.interrupt()
        return workbench.bridge.disconnect()

    @app.post('/api/workbench/assistant/consent', response_model=m.AssistantStatus)
    def consent(request: m.ConsentWrite):
        return workbench.bridge.accept_consent(request)

    @app.get('/api/workbench/materials/{material_id}/questions', response_model=list[m.Question])
    def questions(material_id: str, limit: int = Query(50, ge=1, le=100),
                  before_id: str | None = Query(None, max_length=100)):
        return workbench.questions(material_id, limit, before_id=before_id)

    @app.post('/api/workbench/materials/{material_id}/questions', response_model=m.Question)
    def question_create(material_id: str, request: m.QuestionWrite):
        return workbench.ask(material_id, request)

    @app.get('/api/workbench/books/{book_id}/questions', response_model=list[m.Question])
    def book_questions(book_id: str, limit: int = Query(50, ge=1, le=100),
                       before_id: str | None = Query(None, max_length=100)):
        return workbench.questions(book_id, limit, before_id=before_id, book=True)

    @app.get('/api/workbench/books/{book_id}/source-integrity')
    def book_source_integrity(book_id: str, response: Response, version: str = Query('', max_length=64)):
        response.headers['Cache-Control'] = 'no-store'
        return workbench.book_source_integrity(book_id, version)

    @app.post('/api/workbench/books/{book_id}/questions', response_model=m.Question)
    def book_question_create(book_id: str, request: m.QuestionWrite):
        return workbench.ask(book_id, request, book=True)

    @app.post('/api/workbench/books/{book_id}/notes', response_model=m.NoteSaved)
    def book_note_save(book_id: str, request: m.NoteSave):
        return workbench.save_book_note(book_id, request)

    @app.get('/api/workbench/books/{book_id}/notes', response_model=list[MaterialItem])
    def book_notes(book_id: str):
        return workbench.book_notes(book_id)

    @app.get('/api/workbench/questions/{question_id}', response_model=m.Question)
    def question(question_id: str):
        return workbench.refresh_question(question_id)

    @app.post('/api/workbench/questions/{question_id}/cancel', response_model=m.Question)
    def cancel(question_id: str, request: Write):
        return workbench.cancel(question_id, request.generation)

    @app.post('/api/workbench/questions/{question_id}/review', response_model=m.Question)
    def question_review(question_id: str, request: m.QuestionReview):
        return workbench.review_question(question_id, request)

    @app.get('/api/workbench/history', response_model=m.HistoryPage)
    def history(kind: m.HistoryKind, parent_id: str = '', q: str = Query('', max_length=200),
                page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
        return workbench.history(kind, parent_id, q, page, page_size)

    @app.get('/api/workbench/history/{kind}/{source_id}', response_model=m.HistoryDetail)
    def history_detail(kind: m.HistoryKind, source_id: str, page: int = Query(1, ge=1),
                       page_size: int = Query(30, ge=1, le=100)):
        return workbench.history_detail(kind, source_id, page, page_size)

    @app.post('/api/workbench/history/{kind}/{source_id}/copy', response_model=MaterialItem)
    def history_copy(kind: m.HistoryKind, source_id: str, request: m.HistoryCopy):
        return workbench.copy_history(kind, source_id, request)

    @app.get('/api/workbench/history/{kind}/{source_id}/raw')
    def history_raw(kind: m.HistoryKind, source_id: str):
        info = workbench.history_detail(kind, source_id, 1, 1)['item']
        if not info['downloadable']:
            raise ValueError('该历史内容没有可读取的原件。')
        return StreamingResponse(workbench.history_raw(kind, source_id),
                                 media_type='application/pdf' if info['format'].lower() == 'pdf' else 'text/plain; charset=utf-8',
                                 headers={'Cache-Control': 'no-store'})
