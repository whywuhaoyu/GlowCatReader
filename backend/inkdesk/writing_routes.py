"""原创作品复用工作台的同源写入与数据代次。"""
from . import writing_models as w
from .workbench_models import Question


def register_routes(app, workbench):
    @app.get('/api/workbench/writing/projects', response_model=list[w.ProjectSummary], response_model_exclude_none=True)
    def projects(catalog: bool = False):
        return workbench.writing_projects(catalog)

    @app.post('/api/workbench/writing/projects', response_model=w.Project)
    def create(request: w.ProjectCreate):
        return workbench.writing_create(request)

    @app.get('/api/workbench/writing/projects/{project_id}', response_model=w.Project)
    def detail(project_id: str):
        return workbench.writing_detail(project_id)

    @app.post('/api/workbench/writing/projects/{project_id}', response_model=w.Project)
    def update(project_id: str, request: w.ProjectUpdate):
        return workbench.writing_update(project_id, request)

    @app.post('/api/workbench/writing/projects/{project_id}/delete')
    def delete_project(project_id: str, request: dict):
        return workbench.writing_delete(project_id, str(request.get('generation', '')))

    @app.post('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/delete', response_model=w.Project)
    def delete_chapter(project_id: str, chapter_id: str, request: dict):
        return workbench.writing_chapter_delete(project_id, chapter_id, str(request.get('generation', '')))

    @app.post('/api/workbench/writing/projects/{project_id}/chapters', response_model=w.Project)
    def create_chapter(project_id: str, request: w.ChapterCreate):
        return workbench.writing_chapter_create(project_id, request)

    @app.post('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}', response_model=w.ChapterSaved)
    def update_chapter(project_id: str, chapter_id: str, request: w.ChapterUpdate):
        return workbench.writing_chapter_update(project_id, chapter_id, request)

    @app.post('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/generate', response_model=Question)
    def generate(project_id: str, chapter_id: str, request: w.Generate):
        return workbench.writing_generate(project_id, chapter_id, request)

    @app.get('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/questions', response_model=list[Question])
    def chapter_questions(project_id: str, chapter_id: str):
        return workbench.writing_questions(project_id, chapter_id)

    @app.get('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/revisions', response_model=list[w.ChapterRevision],
             response_model_exclude_none=True)
    def chapter_revisions(project_id: str, chapter_id: str):
        return workbench.writing_revisions(project_id, chapter_id)

    @app.get('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/revisions/page',
             response_model=w.RevisionPage, response_model_exclude_none=True)
    def chapter_revision_page(project_id: str, chapter_id: str, before_revision: int | None = None):
        return workbench.writing_revision_page(project_id, chapter_id, before_revision)

    @app.get('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/revisions/{revision}',
             response_model=w.ChapterRevision, response_model_exclude_none=True)
    def chapter_revision(project_id: str, chapter_id: str, revision: int):
        return workbench.writing_revision(project_id, chapter_id, revision)

    @app.post('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/apply-draft', response_model=w.Project)
    def apply_draft(project_id: str, chapter_id: str, request: w.ApplyDraft):
        return workbench.writing_apply(project_id, chapter_id, request)

    @app.post('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/apply-facts', response_model=w.Project)
    def apply_facts(project_id: str, chapter_id: str, request: w.ApplyFacts):
        return workbench.writing_apply(project_id, chapter_id, request, facts=True)

    @app.get('/api/workbench/writing/projects/{project_id}/questions', response_model=list[Question])
    def preparation_questions(project_id: str):
        return workbench.writing_questions(project_id)

    @app.post('/api/workbench/writing/projects/{project_id}/preparation/generate', response_model=Question)
    def preparation_generate(project_id: str, request: w.PreparationGenerate):
        return workbench.writing_preparation_generate(project_id, request)

    @app.post('/api/workbench/writing/projects/{project_id}/preparation/apply', response_model=w.Project)
    def preparation_apply(project_id: str, request: w.PreparationApply):
        return workbench.writing_preparation_apply(project_id, request)

    @app.post('/api/workbench/writing/projects/{project_id}/preparation/undo', response_model=w.Project)
    def preparation_undo(project_id: str, request: w.PreparationUndo):
        return workbench.writing_preparation_undo(project_id, request)

    @app.get('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/context', response_model=w.ChapterContext)
    def chapter_context(project_id: str, chapter_id: str):
        return workbench.writing_context(project_id, chapter_id)

    @app.post('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/review', response_model=w.Project)
    def chapter_review(project_id: str, chapter_id: str, request: w.ReviewWrite):
        return workbench.writing_review(project_id, chapter_id, request)

    @app.post('/api/workbench/writing/projects/{project_id}/chapters/{chapter_id}/confirm', response_model=w.Project)
    def chapter_confirm(project_id: str, chapter_id: str, request: w.ConfirmChapter):
        return workbench.writing_confirm(project_id, chapter_id, request)

    @app.post('/api/workbench/writing/projects/{project_id}/references', response_model=w.Project)
    def save_reference(project_id: str, request: w.ReferenceWrite):
        return workbench.writing_reference(project_id, request)

    @app.get('/api/workbench/writing/projects/{project_id}/drafts/{object_id}', response_model=w.RecoveryDraft | None)
    def recovery_draft(project_id: str, object_id: str):
        return workbench.writing_draft(project_id, object_id)

    @app.post('/api/workbench/writing/projects/{project_id}/drafts/{object_id}', response_model=w.RecoveryDraft)
    def save_recovery_draft(project_id: str, object_id: str, request: w.DraftSave):
        return workbench.writing_draft(project_id, object_id, request)

    @app.get('/api/workbench/writing/projects/{project_id}/export', response_model=w.ExportResult)
    def export_project(project_id: str, format: str = 'md', chapter_id: str = ''):
        return workbench.writing_export(project_id, format, chapter_id)
