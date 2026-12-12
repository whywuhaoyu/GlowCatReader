"""学习资料的独立本机接口契约。"""
from typing import Literal
from pydantic import Field, model_validator
from .models import Contract


class Write(Contract):
    generation: str = Field(min_length=1)


class CategoryCreate(Write):
    name: str = Field(min_length=1, max_length=200)
    parent_id: str | None = None


class CategoryUpdate(CategoryCreate):
    position: int = Field(default=0, ge=0)


class Category(Contract):
    id: str
    parent_id: str | None
    name: str
    position: int
    created_at: str
    updated_at: str
    count: int = 0


class CategoryTemplate(Write):
    template: Literal['general', 'exam', 'language', 'tech', 'research', 'ruankao']


class TemplateResult(Contract):
    categories: list[Category]
    category_id: str


class MaterialItem(Contract):
    id: str
    kind: Literal['bank', 'document', 'note', 'video']
    title: str
    category_id: str | None
    category_path: list[str]
    created_at: str
    updated_at: str
    format: str
    removed: bool = False
    count: int | None = None
    document_id: str | None = None
    external_path: str | None = None


class MaterialPage(Contract):
    items: list[MaterialItem]
    total: int
    page: int
    page_size: int


class MaterialSource(Contract):
    id: str
    name: str
    kind: Literal['pdf', 'text']
    pages: int


class MaterialCreate(Write):
    kind: Literal['document', 'note', 'video']
    title: str = Field(min_length=1, max_length=200)
    category_id: str | None = None
    path: str | None = None
    document_id: str | None = None
    body: str = Field(default='', max_length=10_000_000)
    format: Literal['markdown', 'text'] | None = None

    @model_validator(mode='after')
    def source_choice(self):
        if self.path and self.document_id:
            raise ValueError('原文件路径与已有来源只能选择一项')
        if self.kind == 'video' and (not self.path or self.document_id):
            raise ValueError('请为视频选择本机原文件')
        if self.kind == 'document' and not (self.path or self.document_id):
            raise ValueError('请选择 PDF 或已有 PDF 来源')
        return self


class MaterialUpdate(Write):
    title: str = Field(min_length=1, max_length=200)
    category_id: str | None = None


class MoveItem(Contract):
    id: str
    kind: Literal['bank', 'document', 'note', 'video']


class MaterialsMove(Write):
    items: list[MoveItem] = Field(min_length=1, max_length=1000)
    category_id: str | None = None


class VideoRelink(Write):
    path: str = Field(min_length=1)


class Note(Contract):
    body: str
    revision: int
    format: Literal['markdown', 'text']


class NoteWrite(Write):
    body: str = Field(max_length=10_000_000)
    expected_revision: int = Field(ge=0)


class VideoProgress(Contract):
    position: float
    duration: float
    updated_at: str


class ProgressWrite(Write):
    position: float = Field(ge=0, allow_inf_nan=False)
    duration: float = Field(ge=0, allow_inf_nan=False)


class QuestionImport(Write):
    bank_id: str
    page_start: int = Field(default=1, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    layout: Literal['auto', 'single', 'double'] = 'auto'
    ocr: bool = False

    @model_validator(mode='after')
    def page_range(self):
        if self.page_end is not None and self.page_end < self.page_start:
            raise ValueError('结束页不能早于开始页')
        return self
