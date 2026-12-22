"""光猫阅读本机接口请求。"""
from typing import Any, Literal, get_args
import re
from pydantic import BaseModel, Field, ConfigDict, model_validator

QuestionType = Literal['short_answer', 'single_choice', 'multiple_choice', 'true_false', 'essay', 'case_analysis']
SUBJECTIVE_TYPES = ('short_answer', 'essay', 'case_analysis')
Mastery = Literal['unknown', 'learning', 'familiar', 'mastered']
MASTERY_LEVELS = get_args(Mastery)


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid')


class EvaluationPoint(BaseModel):
    model_config = ConfigDict(extra='allow')
    index: int = Field(ge=0)
    status: Literal['covered', 'partial', 'missing', 'incorrect', 'uncertain']
    evidence: str = ''
    reason: str = ''
    comment: str = ''


class Evaluation(BaseModel):
    model_config = ConfigDict(extra='allow')
    summary: str
    points: list[EvaluationPoint] = Field(default_factory=list)
    score: float | None = Field(default=None, ge=0, le=100)
    mastery: Mastery | None = None
    uncertain: bool = False


class Option(Contract):
    id: str = Field(min_length=1, max_length=20)
    text: str = Field(min_length=1)


class Source(Contract):
    document_id: str = ''
    kind: Literal['pdf', 'docx', 'sheet', 'text'] = 'pdf'
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    block_start: int | None = Field(default=None, ge=1)
    block_end: int | None = Field(default=None, ge=1)
    sheet: str = ''
    row_start: int | None = Field(default=None, ge=1)
    row_end: int | None = Field(default=None, ge=1)
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    book_id: str = ''
    book_version: str = ''
    book_location: int | None = Field(default=None, ge=1)
    book_location_unit: Literal['chapter', 'page', ''] = ''
    book_offset: int | None = Field(default=None, ge=0)

    @model_validator(mode='after')
    def validate_location(self):
        if self.book_id:
            if (not re.fullmatch(r'[0-9a-f]{64}', self.book_version) or self.book_location is None
                    or self.book_location_unit not in ('chapter', 'page')):
                raise ValueError('题目的书籍来源位置不完整')
        elif self.book_version or self.book_location is not None or self.book_location_unit or self.book_offset is not None:
            raise ValueError('题目的书籍来源缺少书籍标识')
        prefix = {'pdf': 'page', 'docx': 'block', 'sheet': 'row', 'text': 'line'}[self.kind]
        start = getattr(self, prefix + '_start') or 1
        end = getattr(self, prefix + '_end') or start
        if end < start:
            raise ValueError('来源结束位置不能早于开始位置')
        for other in ('page', 'block', 'row', 'line'):
            if other != prefix and (getattr(self, other + '_start') is not None or getattr(self, other + '_end') is not None):
                raise ValueError('来源位置与文档类型不一致')
        if self.kind == 'sheet' and not self.sheet.strip():
            raise ValueError('表格来源必须包含工作表名称')
        setattr(self, prefix + '_start', start)
        setattr(self, prefix + '_end', end)
        return self


class CasePart(Contract):
    id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,40}$')
    title: str = Field(min_length=1, max_length=20000)
    reference: str = ''
    explanation: str = ''


class Question(Contract):
    id: str = ''
    bank_id: str = ''
    chapter: str = Field(default='未分章', min_length=1, max_length=200)
    number: str = ''
    title: str = Field(min_length=1, max_length=60000)
    question_type: QuestionType = 'short_answer'
    options: list[Option] = Field(default_factory=list)
    correct: list[str] = Field(default_factory=list)
    reference: str = ''
    explanation: str = ''
    tags: list[str] = Field(default_factory=list)
    material: str = ''
    parts: list[CasePart] = Field(default_factory=list, max_length=40)
    source_label: str = ''
    source_id: str = ''
    source: Source | None = None
    attachments: list[str] = Field(default_factory=list)
    version: int = Field(default=1, ge=1)
    archived: bool = False

    @model_validator(mode='after')
    def validate_choices(self):
        if self.id and not re.fullmatch(r'[A-Za-z0-9:_-]{1,120}', self.id):
            raise ValueError('题目固定标识无效')
        ids = [o.id for o in self.options]
        if len(ids) != len(set(ids)) or len(self.correct) != len(set(self.correct)):
            raise ValueError('选项和答案编号不能重复')
        if self.question_type == 'true_false':
            if self.correct and self.correct not in [['true'], ['false']]:
                raise ValueError('判断题答案必须是 true 或 false')
        elif self.question_type not in SUBJECTIVE_TYPES:
            if any(c not in ids for c in self.correct):
                raise ValueError('答案引用了不存在的选项')
            if self.question_type == 'single_choice' and len(self.correct) > 1:
                raise ValueError('单选题只能有一个答案')
        if len({p.id for p in self.parts}) != len(self.parts):
            raise ValueError('案例小问编号不能重复')
        if self.parts and self.question_type != 'case_analysis':
            raise ValueError('只有案例分析题使用分小问作答')
        return self

    def require_answer(self):
        if self.question_type in SUBJECTIVE_TYPES and not self.reference.strip():
            raise ValueError('请补充参考答案后再入库')
        if self.question_type == 'case_analysis' and (not self.material.strip() or not self.parts or any(not p.reference.strip() for p in self.parts)):
            raise ValueError('案例分析需提供案例材料及每个小问的题干、参考答案')
        if self.question_type not in SUBJECTIVE_TYPES and not self.correct:
            raise ValueError('请指定标准答案后再入库')
        if self.question_type in ['single_choice', 'multiple_choice'] and len(self.options) < 2:
            raise ValueError('选择题至少需要两个选项')


class Answer(Contract):
    text: str = Field(default='', max_length=60000)
    choices: list[str] = Field(default_factory=list)
    parts: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode='after')
    def validate_parts(self):
        if len(self.parts) > 40 or any(not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', k) or len(v) > 20000 for k, v in self.parts.items()) or sum(map(len, self.parts.values())) > 60000:
            raise ValueError('案例分问答案过长或编号无效')
        return self


class Draft(Contract):
    generation: str
    question_id: str
    revision: int = Field(ge=1)
    answer: Answer
    peeked: bool = False


class Submission(Draft):
    submission_id: str = Field(min_length=8, max_length=100)


class Rating(Contract):
    generation: str
    mastery: Mastery


class Missed(Contract):
    generation: str
    points: list[int]


class Session(Contract):
    bank_id: str
    chapters: list[str] = Field(default_factory=list)
    question_type: str = 'all'
    priority: str = 'all'
    range: str = 'all'
    order: Literal['sequential', 'random'] = 'sequential'
    queue: list[str] = Field(default_factory=list)
    index: int = Field(default=0, ge=0)
    completed: bool = False
    mode: Literal['practice', 'review'] = 'practice'
    blind: bool = False
    prepared_ids: list[str] = Field(default_factory=list)
    round_submitted: list[str] = Field(default_factory=list)
    query: str = ''


class SessionWrite(Contract):
    generation: str
    session: Session


class ReviewCreate(Contract):
    generation: str
    bank_id: str
    chapters: list[str] = Field(min_length=1)
    scope: Literal['all', 'answered', 'weak'] = 'all'
    order: Literal['sequential', 'random'] = 'sequential'
    method: Literal['written', 'oral']
    question_ids: list[str] | None = None


class ReviewPosition(Contract):
    generation: str
    index: int = Field(ge=0)


class ReviewShuffle(Contract):
    generation: str


class ReviewDraft(Contract):
    generation: str
    question_id: str
    revision: int = Field(ge=1)
    answer: Answer


class ReviewPeek(Contract):
    generation: str
    question_id: str


class ReviewSubmission(ReviewDraft):
    submission_id: str = Field(min_length=8, max_length=100)


class ReviewRating(Contract):
    generation: str
    question_id: str
    mastery: Mastery
    note: str = Field(default='', max_length=2000)


class BankWrite(Contract):
    generation: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=200)
    category_id: str | None = None


class BankDelete(Contract):
    generation: str
    confirmation_title: str
    state_token: str = Field(pattern=r'^[a-f0-9]{64}$')


class QuestionWrite(Contract):
    generation: str
    question: Question


class IdsAction(Contract):
    generation: str
    ids: list[str]


class PreferenceWrite(Contract):
    generation: str = Field(min_length=1, max_length=100)
    items: dict[str, Any]


class FileAction(Contract):
    path: str


class ImportCreate(Contract):
    path: str
    bank_id: str
    page_start: int = Field(default=1, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    ocr: bool = False
    layout: Literal['auto', 'single', 'double'] = 'auto'


class CandidateWrite(Contract):
    generation: str
    question: Question
    reviewed: bool = False
    allow_conflict: bool = False


class CandidateSelection(Contract):
    generation: str
    ids: list[str]


class AiSettings(Contract):
    enabled: bool = True
    auto_apply: bool = False
    model: str = Field(default='qwen3:4b', pattern=r'^[A-Za-z0-9_.:/-]{1,120}$')

    @model_validator(mode='after')
    def manual_mastery_only(self):
        # 保留旧配置字段，但主观题掌握程度只接受人工确认。
        self.auto_apply = False
        return self


class MigrationCommit(Contract):
    generation: str
    path: str
    fingerprint: str


class RestoreCommit(MigrationCommit):
    confirmation: str | None = Field(default=None, min_length=1, max_length=100)
