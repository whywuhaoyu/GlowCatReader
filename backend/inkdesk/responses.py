"""本机 API 响应契约。旧版迁移原文作为 JSON 附加字段保留。"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, JsonValue
from .models import Answer, AiSettings, Mastery, Question, Session


class Record(BaseModel):
    model_config = ConfigDict(extra='allow')


class Health(BaseModel):
    app: Literal['InkDesk']
    version: str
    pid: int


class Bank(Record):
    id: str
    title: str
    category_id: str | None = None
    count: int = 0


class BankDeletePreview(BaseModel):
    bank_id: str
    title: str
    generation: str
    state_token: str
    can_delete: bool
    reason: str
    questions: int
    attempts: int
    progress: int
    drafts: int
    sessions: int
    review_rounds: int
    review_items: int
    exam_rounds: int
    exam_items: int
    teacher_rounds: int
    teacher_items: int
    teacher_attempts: int
    import_candidates: int
    import_jobs: int
    evaluation_jobs: int
    jobs: int
    running_jobs: int


class BankDeleteStatus(BaseModel):
    phase: str = 'idle'
    message: str = ''
    completed_bytes: int = 0
    total_bytes: int = 0


class BankDeleteResult(Record):
    deleted_bank_id: str
    title: str
    generation: str
    selected_bank: str
    backup: dict[str, JsonValue]
    journal_warning: str | None = None


class Progress(Record):
    draft: Answer
    revision: int
    committed_revision: int
    editing: bool
    peeked: bool
    reveal: bool
    mastery: Mastery | None
    mastery_source: str | None
    last_id: str | None
    legacy_count: int


class Attempt(Record):
    id: str
    question_id: str
    submitted_at: str
    question_snapshot: Question
    answer: Answer
    peeked: bool
    mastery: Mastery | None
    mastery_source: str | None
    missed_points: list[int]
    previous_missed_points: list[int]
    evaluation: dict[str, JsonValue] | None
    origin: Literal['inkdesk', 'legacy']
    revision: int


class Bootstrap(BaseModel):
    generation: str
    banks: list[Bank]
    selected_bank: str
    data_root: str
    notice: str | None
    ai: AiSettings


class BankData(BaseModel):
    questions: list[Question]
    progress: dict[str, Progress]
    session: Session | None


class ReviewItem(Record):
    draft: Answer
    revision: int
    peeked: bool
    revealed: bool
    attempt_id: str | None
    prior_attempt_id: str | None
    mastery: Mastery | None
    note: str
    finished_at: str | None


class ReviewRound(Record):
    id: str
    bank_id: str
    chapters: list[str]
    scope: Literal['all', 'answered', 'weak']
    order: Literal['sequential', 'random']
    method: Literal['written', 'oral']
    queue: list[str]
    index: int
    status: Literal['active', 'completed', 'abandoned']
    created_at: str
    finished_at: str | None
    items: dict[str, ReviewItem] = {}


class Job(BaseModel):
    id: str
    kind: str
    status: Literal['queued', 'running', 'paused', 'failed', 'done']
    data: dict[str, JsonValue]
    created_at: str


class CandidateData(Record):
    question: Question
    warning: str = ''
    allow_conflict: bool = False


class Candidate(BaseModel):
    id: str
    job_id: str
    data: CandidateData
    reviewed: Literal[0, 1]
    committed_id: str | None


class AiStatus(Record):
    enabled: bool
    ready: bool
    model: str
    owned: bool
    phase: Literal['disabled', 'starting', 'loading', 'ready', 'stopping', 'failed'] = 'disabled'
    message: str = ''
    port: int | None = None


class Backup(Record):
    name: str
    path: str
    bytes: int


class Ok(BaseModel):
    ok: bool = True


class CreatedId(BaseModel):
    id: str


class CreatedJob(BaseModel):
    job_id: str


class Document(BaseModel):
    id: str
    name: str
    path: str
    pages: int
    sha256: str


class ImportResult(BaseModel):
    imported: int
    duplicates: int


class MigrationResult(BaseModel):
    imported: int
    skipped: int
    message: str


class MigrationPreview(BaseModel):
    fingerprint: str
    exported_at: str
    record_count: int
    answered: int
    drafts: int
    conflicts: list[str]
    already_imported: bool
    session: Session


class RestorePreview(BaseModel):
    comic_download_files: int = 0
    comic_download_pages: int = 0
    comic_archive_files: int = 0
    comic_partial_pages: int = 0
    comic_missing_pages: int = 0
    comic_linked_chapters: int = 0
    comic_copied_chapters: int = 0
    fingerprint: str
    created_at: str
    files: int
    bytes: int


class RestoreResult(BaseModel):
    generation: str
    rollback: Backup
    message: str


class Text(BaseModel):
    text: str


class Asset(BaseModel):
    path: str
