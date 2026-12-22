"""原创写作契约；准备、候选、人工审阅与章节确认分别保存。"""
from typing import Literal
from pydantic import Field
from .models import Contract
from .material_models import Write

MemoryKind = Literal['fact', 'summary', 'character', 'event', 'foreshadow']


class CharacterCard(Contract):
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(default='', max_length=200)
    aliases: str = Field(default='', max_length=500)
    role: str = Field(default='', max_length=1000)
    goal: str = Field(default='', max_length=2000)
    secret: str = Field(default='', max_length=2000)
    knowledge: str = Field(default='', max_length=4000)


class ChapterPlan(Contract):
    chapter_id: str = Field(min_length=1, max_length=100)
    title: str = Field(default='', max_length=200)
    events: str = Field(default='', max_length=6000)
    character_ids: list[str] = Field(default_factory=list, max_length=100)
    conflict: str = Field(default='', max_length=3000)
    actions: str = Field(default='', max_length=4000)
    hook: str = Field(default='', max_length=2000)
    # 旧章纲空列表沿用全部人物。明确取消全部后，空列表只代表不引用。
    exclude_characters: bool = Field(default=False, exclude_if=lambda value: not value)


class PreparationCandidate(Contract):
    goal: str = Field(default='', max_length=2000)
    setting: str = Field(default='', max_length=20000)
    character_cards: list[CharacterCard] = Field(default_factory=list, max_length=100)
    chapter_plans: list[ChapterPlan] = Field(default_factory=list, max_length=100)


class PreparationData(Contract):
    # 正式资料和撤回快照可包含整部作品。旧问答仍按可缺省的 PreparationCandidate 读取。
    goal: str = Field(max_length=2000)
    setting: str = Field(max_length=20000)
    character_cards: list[CharacterCard] = Field(max_length=100)
    chapter_plans: list[ChapterPlan] = Field(max_length=1000)


class PreparationResult(PreparationData):
    chapter_plans: list[ChapterPlan] = Field(max_length=100)


class ReviewFinding(Contract):
    id: str = Field(min_length=1, max_length=100)
    category: Literal['causality', 'time', 'motivation', 'knowledge', 'setting', 'repetition']
    quote: str = Field(min_length=1, max_length=2000)
    issue: str = Field(min_length=1, max_length=2000)
    evidence: str = Field(min_length=1, max_length=4000)
    suggestion: str = Field(default='', max_length=4000)
    offset: int = Field(default=0, ge=0)
    end_offset: int | None = Field(default=None, ge=0)
    chapter_revision: int | None = Field(default=None, ge=0)
    resolution: Literal['pending', 'modified', 'ignored', 'question'] = 'pending'


class ReviewDecision(Contract):
    finding_id: str = Field(min_length=1, max_length=100)
    resolution: Literal['modified', 'ignored', 'question']
    note: str = Field(default='', max_length=2000)


class ManualReview(Contract):
    chapter_revision: int = Field(ge=0)
    dependencies: dict[str, str] = Field(default_factory=dict)
    question_id: str = ''
    decisions: list[ReviewDecision] = Field(default_factory=list)
    reviewed_at: str
    stale: bool = False


class ChapterConfirmation(Contract):
    id: str
    chapter_revision: int = Field(ge=0)
    dependencies: dict[str, str] = Field(default_factory=dict)
    memory_ids: list[str] = Field(default_factory=list)
    reviewed_at: str
    confirmed_at: str
    stale: bool = False


class Fact(Contract):
    id: str
    text: str
    chapter_id: str
    quote: str = ''
    chapter_revision: int = 0
    kind: MemoryKind = 'fact'
    character_id: str = ''
    dependencies: dict[str, str] = Field(default_factory=dict)
    confirmation_id: str = ''
    stale: bool = False


class WritingReference(Contract):
    id: str = Field(min_length=1, max_length=100)
    kind: Literal['excerpt', 'analysis', 'legacy']
    title: str = Field(min_length=1, max_length=200)
    book_id: str = Field(default='', max_length=100)
    version: str = Field(default='', max_length=100)
    page: int | None = Field(default=None, ge=1)
    quote: str = Field(default='', max_length=20000)
    question_id: str = Field(default='', max_length=100)
    text: str = Field(default='', max_length=100000)
    enabled: bool = True
    created_at: str = ''
    offset: int | None = Field(default=None, ge=0, exclude_if=lambda value: value is None)
    end_offset: int | None = Field(default=None, ge=0, exclude_if=lambda value: value is None)


class Chapter(Contract):
    id: str
    title: str
    note_id: str
    body: str
    revision: int
    updated_at: str
    review: ManualReview | None = None
    confirmation: ChapterConfirmation | None = None


class ChapterRevision(Contract):
    revision: int
    body: str
    error: str | None = None


class RevisionSummary(Contract):
    revision: int
    preview: str
    error: str | None = None


class RevisionPage(Contract):
    items: list[RevisionSummary]
    total: int
    has_more: bool


class ChapterSummary(Contract):
    id: str
    title: str
    updated_at: str
    words: int


class ProjectSummary(Contract):
    id: str
    title: str
    goal: str
    setting: str
    updated_at: str
    revision: int
    chapter_count: int
    chapters: list[ChapterSummary] | None = None


class ChapterSaved(Contract):
    project_id: str
    revision: int
    updated_at: str
    saved_revision: int
    chapter: Chapter
    plan_title: str | None = None
    can_undo_preparation: bool
    stale_reviews: list[str]
    stale_confirmations: list[str]
    stale_facts: list[str]


class Project(Contract):
    can_undo_preparation: bool = False
    id: str
    title: str
    goal: str
    setting: str
    characters: str
    outline: str
    character_cards: list[CharacterCard] = Field(default_factory=list)
    chapter_plans: list[ChapterPlan] = Field(default_factory=list)
    references: list[WritingReference] = Field(default_factory=list)
    use_legacy_reference: bool = False
    facts: list[Fact]
    revision: int
    created_at: str
    updated_at: str
    chapters: list[Chapter]


class ProjectCreate(Write):
    request_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    goal: str = Field(default='', max_length=2000)
    setting: str = Field(default='', max_length=20000)
    characters: str = Field(default='', max_length=20000)
    outline: str = Field(default='', max_length=30000)


class ProjectUpdate(ProjectCreate):
    expected_revision: int = Field(ge=0)
    character_cards: list[CharacterCard] | None = Field(default=None, max_length=100)
    chapter_plans: list[ChapterPlan] | None = Field(default=None, max_length=1000)
    use_legacy_reference: bool | None = None


class ChapterCreate(Write):
    request_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default='', max_length=1_000_000)


class ChapterUpdate(Write):
    request_id: str | None = Field(default=None, min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(max_length=1_000_000)


class Generate(Write):
    request_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)
    project_revision: int = Field(ge=0)
    instruction: str = Field(default='', max_length=350)
    kind: Literal['draft', 'rewrite', 'facts', 'review'] = 'draft'
    resume_question_id: str | None = Field(default=None, min_length=1, max_length=100)
    continue_question_id: str | None = Field(default=None, min_length=1, max_length=100)
    continue_reviewed_revision: int | None = Field(default=None, ge=1)


class PreparationGenerate(Write):
    request_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)
    instruction: str = Field(default='', max_length=350)
    resume_question_id: str | None = Field(default=None, min_length=1, max_length=100)


class PreparationApply(Write):
    request_id: str = Field(min_length=1, max_length=100)
    question_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)
    candidate: PreparationResult
    replace_missing: bool = Field(default=False, strict=True)


class PreparationUndo(Write):
    request_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)


class ApplyDraft(Write):
    request_id: str = Field(min_length=1, max_length=100)
    question_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)
    expected_reviewed_revision: int | None = Field(default=None, ge=0)


class FactEdit(Contract):
    id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=2000)
    quote: str = Field(min_length=1, max_length=2000)
    kind: MemoryKind = 'fact'
    character_id: str = Field(default='', max_length=100)


class ApplyFacts(ApplyDraft):
    project_revision: int = Field(ge=0)
    selected_ids: list[str] = Field(min_length=1, max_length=20)
    edited_facts: list[FactEdit] = Field(default_factory=list, max_length=20)


class ChapterContext(Contract):
    dependencies: dict[str, str]
    context: str
    body: str
    chapter_revision: int
    warnings: list[str] = Field(default_factory=list)


class ReviewWrite(Write):
    request_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)
    dependencies: dict[str, str]
    question_id: str = Field(default='', max_length=100)
    decisions: list[ReviewDecision] = Field(default_factory=list, max_length=100)


class ConfirmChapter(Write):
    request_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)
    dependencies: dict[str, str]
    question_id: str = Field(default='', max_length=100)
    selected_ids: list[str] = Field(default_factory=list, max_length=20)
    edited_facts: list[FactEdit] = Field(default_factory=list, max_length=20)


class ReferenceWrite(Write):
    request_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)
    reference: WritingReference


class DraftContent(Contract):
    title: str = Field(default='', max_length=200)
    body: str = Field(default='', max_length=1_000_000)
    goal: str = Field(default='', max_length=2000)
    setting: str = Field(default='', max_length=20000)
    characters: str = Field(default='', max_length=20000)
    outline: str = Field(default='', max_length=30000)
    character_cards: list[CharacterCard] = Field(default_factory=list, max_length=100)
    chapter_plans: list[ChapterPlan] = Field(default_factory=list, max_length=1000)
    use_legacy_reference: bool = False


class DraftSave(Write):
    base_revision: int = Field(ge=0)
    content: DraftContent
    expected_saved_at: str = ''
    dismissed: bool = False


class RecoveryDraft(Contract):
    project_id: str
    object_id: str
    generation: str
    base_revision: int
    content: DraftContent
    saved_at: str
    dismissed: bool = False
    conflicts: bool = False


class ExportResult(Contract):
    filename: str
    content: str
    format: Literal['md', 'txt']
    unconfirmed: list[str]
