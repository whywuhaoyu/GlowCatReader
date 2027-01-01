"""阅读工作台的本机接口；来源、版本与数据代次显式传递。"""
from typing import Literal
from pydantic import Field, SecretStr, model_validator
from .models import Contract
from .material_models import MaterialItem, Write
from .writing_models import PreparationCandidate, ReviewFinding

HistoryKind = Literal['knowledge', 'reading', 'notebook', 'chat', 'learning']
AssistantMode = Literal['study', 'fiction']
AssistantScope = Literal['document', 'selection', 'chapter', 'knowledge', 'progress']
AssistantTask = Literal['question', 'summary', 'outline', 'quiz', 'plot', 'characters', 'preferences', 'rewrite', 'writing_draft', 'writing_facts', 'writing_preparation', 'writing_review']


class Coverage(Contract):
    page: int = Field(ge=1)
    offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=0)


class FactCandidate(Contract):
    id: str
    text: str
    quote: str = ''
    kind: Literal['fact', 'summary', 'character', 'event', 'foreshadow'] = 'fact'
    character_id: str = ''


class ReviewedVersion(Contract):
    revision: int = Field(ge=1)
    text: str
    saved_at: str


class ReadingState(Contract):
    page: int = Field(default=1, ge=1)
    zoom: float = Field(default=1, ge=.25, le=4, allow_inf_nan=False)
    scroll: float = Field(default=0, ge=0, allow_inf_nan=False)
    updated_at: str = ''


class ReadingWrite(Write):
    version: str = Field(min_length=1)
    page: int = Field(ge=1)
    zoom: float = Field(ge=.25, le=4, allow_inf_nan=False)
    scroll: float = Field(ge=0, allow_inf_nan=False)


class Annotation(Contract):
    id: str
    material_id: str
    version: str
    page: int
    quote: str
    body: str
    created_at: str


class AnnotationWrite(Write):
    request_id: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1)
    page: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=20_000)
    body: str = Field(default='', max_length=100_000)


class Source(Contract):
    kind: Literal['document', 'knowledge'] = 'document'
    knowledge_base_id: str = ''
    id: str
    material_id: str
    book_id: str = ''
    version: str
    title: str
    page: int | None = None
    location_unit: Literal['page', 'chapter', 'position', ''] = ''
    offset: int | None = Field(default=None, ge=0)
    quote: str


class SourceIntegrity(Contract):
    verified: bool
    reason: str = ''


class Question(Contract):
    id: str
    material_id: str
    version: str
    question: str
    scope: AssistantScope
    knowledge_base_id: str = ''
    knowledge_version: str = ''
    parent_question_id: str | None = None
    conversation_id: str = ''
    page: int | None = None
    offset: int | None = Field(default=None, ge=0)
    selection: str = ''
    status: Literal['preparing', 'running', 'completed', 'cancelled', 'failed', 'interrupted']
    text: str = ''
    error: str = ''
    sources: list[Source] = Field(default_factory=list)
    created_at: str
    updated_at: str
    model_name: str = ''
    task_kind: AssistantTask = 'question'
    assistant_mode: AssistantMode = 'study'
    preferences: str = ''
    resumed_from: str = ''
    model_instance: str = ''
    pipeline_revision: str = ''
    stage: Literal['preparing', 'summarizing', 'answering', 'finished'] = 'preparing'
    stage_completed: int = Field(default=0, ge=0)
    stage_total: int = Field(default=0, ge=0)
    partial_summaries: list[str] = Field(default_factory=list)
    reduced_summaries: list[list[str]] = Field(default_factory=list)
    stage_detail: str = ''
    coverage: list[Coverage] = Field(default_factory=list)
    stage_draft: str = ''
    reviewed_text: str = ''
    reviewed_at: str = ''
    reviewed_revision: int = Field(default=0, ge=0)
    reviewed_versions: list[ReviewedVersion] = Field(default_factory=list)
    continued_from: str = ''
    continued_revision: int | None = Field(default=None, ge=1)
    termination_reason: Literal['', 'normal', 'length', 'network', 'cancelled', 'interrupted', 'parse', 'error', 'filtered', 'tool_call', 'incomplete'] = ''
    writing_project_id: str = ''
    writing_chapter_id: str = ''
    writing_operation: Literal['', 'draft', 'rewrite'] = ''
    writing_chapter_revision: int | None = None
    writing_project_revision: int | None = None
    writing_context: str = ''
    writing_body: str = ''
    writing_dependencies: dict[str, str] = Field(default_factory=dict)
    writing_stale: bool = False
    writing_stale_reason: str = ''
    preparation_candidate: PreparationCandidate | None = None
    review_findings: list[ReviewFinding] = Field(default_factory=list)
    fact_candidates: list[FactCandidate] = Field(default_factory=list)
    provider: Literal['local', 'external', 'legacy'] = 'legacy'
    quiz_bank_id: str = ''
    quiz_type: Literal['short_answer', 'single_choice', 'multiple_choice', 'true_false'] = 'short_answer'
    quiz_count: Literal[5, 10] = 5
    quiz_batch_id: str = ''

    @model_validator(mode='after')
    def independent_legacy_conversation(self):
        if not self.conversation_id:
            self.conversation_id = self.id
        if not self.termination_reason and self.status in ('completed', 'cancelled', 'interrupted'):
            self.termination_reason = 'normal' if self.status == 'completed' else self.status
        return self


class QuestionWrite(Write):
    request_id: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=8000)
    scope: AssistantScope = 'document'
    knowledge_base_id: str = Field(default='', max_length=4096)
    parent_question_id: str | None = Field(default=None, min_length=1, max_length=100)
    page: int | None = Field(default=None, ge=1)
    offset: int | None = Field(default=None, ge=0)
    selection: str = Field(default='', max_length=20_000)
    task_kind: Literal['question', 'summary', 'outline', 'plot', 'characters', 'preferences', 'rewrite', 'writing_draft', 'writing_facts', 'writing_preparation', 'writing_review'] = 'question'
    assistant_mode: AssistantMode = 'study'
    preferences: str = Field(default='', max_length=4000)
    resume_question_id: str | None = Field(default=None, min_length=1, max_length=100)
    continue_question_id: str | None = Field(default=None, min_length=1, max_length=100)
    continue_reviewed_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def require_selection(self):
        if self.resume_question_id and self.continue_question_id:
            raise ValueError('继续检查点与接写人工候选不能同时选择。')
        if bool(self.continue_question_id) != (self.continue_reviewed_revision is not None):
            raise ValueError('接写人工候选需要保留候选及其修订版本。')
        if self.continue_question_id and self.task_kind != 'writing_draft':
            raise ValueError('只有正文草稿可以基于人工候选接写。')
        if not self.question.strip():
            raise ValueError('请输入问题')
        if self.scope == 'selection' and (not self.selection.strip() or self.page is None):
            raise ValueError('请先在单页中选择需要解释的文字')
        if self.scope == 'chapter' and self.page is None:
            raise ValueError('请选择需要整理的章节')
        if self.scope == 'progress' and (self.page is None or self.offset is None or self.selection):
            raise ValueError('请保留截至当前阅读位置的章节和正文位置')
        if self.task_kind in ('plot', 'characters', 'preferences', 'rewrite') and self.assistant_mode != 'fiction':
            raise ValueError('请在小说助手中使用此功能')
        if self.task_kind == 'preferences' and not self.preferences.strip():
            raise ValueError('请先填写自己的阅读偏好规则')
        if self.scope == 'document' and self.selection:
            raise ValueError('解释选文时请选择选文范围')
        if self.scope == 'knowledge' and (self.selection or self.page is not None or self.offset is not None):
            raise ValueError('知识库提问不使用当前资料的选文或页码')
        if self.scope == 'knowledge' and not self.knowledge_base_id.strip():
            raise ValueError('请先选择用于回答的知识库')
        if self.scope != 'knowledge' and self.knowledge_base_id:
            raise ValueError('请在知识库范围中选择知识库')
        return self


class NoteSave(Write):
    request_id: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=1_000_000)
    target_note_id: str | None = None
    expected_revision: int | None = Field(default=None, ge=0)
    question_id: str | None = None
    annotation_id: str | None = None


class QuestionReview(Write):
    expected_updated_at: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=100_000)


class NoteSaved(Contract):
    material: MaterialItem
    revision: int


class SourceLink(Contract):
    system: Literal['InkDesk', 'DeepTutor']
    scope: Literal['document', 'selection', 'chapter', 'knowledge', 'progress', ''] = ''
    material_id: str | None = None
    book_id: str | None = None
    title: str
    version: str = ''
    page: int | None = None
    location_unit: Literal['page', 'chapter', 'position', ''] = ''
    offset: int | None = Field(default=None, ge=0)
    quote: str = ''
    question_id: str | None = None
    sources: list[Source] = Field(default_factory=list)


class Reading(Contract):
    material: MaterialItem
    version: str
    note_revision: int | None
    pages: int
    body: str
    original_url: str | None
    state: ReadingState
    annotations: list[Annotation]
    notes: list[MaterialItem]
    questions: list[Question]
    source_links: list[SourceLink] = Field(default_factory=list)


class RecentReading(ReadingState):
    material: MaterialItem


class Recent(Contract):
    reading: list[RecentReading]
    notes: list[MaterialItem]


class ModelInfo(Contract):
    name: str = ''
    location: Literal['local', 'external', 'unconfigured'] = 'unconfigured'
    configured: bool = False


class AssistantStatus(Contract):
    phase: Literal['offline', 'starting', 'ready', 'error', 'stopping']
    message: str
    owned: bool
    model: ModelInfo = Field(default_factory=ModelInfo)
    consent_required: bool = False
    consent_key: str = ''
    instance_id: str = ''
    multi_turn: bool = False
    knowledge_qa: bool = False


class KnowledgeBase(Contract):
    id: str
    title: str
    document_count: int = Field(ge=0)
    status: Literal['ready', 'unavailable']
    reason: str = ''


class ConsentWrite(Write):
    consent_key: str = Field(min_length=1, max_length=300)


class AssistantConfig(Contract):
    provider: Literal['local', 'external']
    base_url: str = ''
    model: str = ''
    has_key: bool = False
    key_detached: bool = False
    revision: str = ''


class AssistantRevision(Write):
    revision: str | None = Field(default=None, max_length=64)

    def check_revision(self, config):
        if self.revision is not None and self.revision != config.get('revision', ''):
            raise ValueError('模型配置已变化。请重新打开设置，核对接口后再保存。')


class AssistantConfigWrite(AssistantRevision):
    reuse_key: bool = False
    provider: Literal['local', 'external']
    base_url: str = Field(default='', max_length=2048)
    model: str = Field(default='', max_length=200)


class AssistantKeyWrite(AssistantRevision):
    key: SecretStr


class HistoryItem(Contract):
    id: str
    kind: HistoryKind
    title: str
    summary: str = ''
    created_at: str = ''
    updated_at: str = ''
    has_children: bool = False
    downloadable: bool = False
    format: str = ''
    status: Literal['available', 'unavailable', 'external'] = 'available'
    readonly: bool = True


class HistoryPage(Contract):
    items: list[HistoryItem]
    total: int
    page: int
    page_size: int


class HistoryRecord(Contract):
    id: str
    title: str = ''
    role: str = ''
    text: str
    created_at: str = ''


class HistoryDetail(Contract):
    item: HistoryItem
    records: list[HistoryRecord]
    total: int
    page: int
    page_size: int


class HistoryCopy(Write):
    request_id: str = Field(min_length=1, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    record_ids: list[str] = Field(default_factory=list, max_length=100)
