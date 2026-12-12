"""书籍与阅读器的本机接口参数。"""
from typing import Any, Literal
from pydantic import Field
from .models import Contract


class Write(Contract):
    generation: str = Field(min_length=1, max_length=100)


class BookIds(Write):
    book_ids: list[str] = Field(min_length=1, max_length=2000)


class Scan(Contract):
    paths: list[str] = Field(min_length=1, max_length=100)
    max_depth: int = Field(default=1, ge=0, le=10)


class ScanStart(Write):
    paths: list[str] = Field(min_length=1, max_length=100)
    max_depth: int = Field(default=1, ge=0, le=10)


class Preview(Contract):
    path: str = Field(min_length=1, max_length=32767)
    sha256: str = Field(min_length=64, max_length=64, pattern='^[0-9a-f]{64}$')
    encoding: Literal['utf-8', 'utf-8-sig', 'gb18030']


class SearchStart(Write):
    query: str = Field(min_length=1, max_length=500)


class ImportItem(Contract):
    path: str = Field(min_length=1, max_length=32767)
    sha256: str = Field(min_length=64, max_length=64, pattern='^[0-9a-f]{64}$')
    category_id: str | None = None
    encoding: Literal['', 'utf-8', 'utf-8-sig', 'gb18030'] = ''


class Import(Write):
    items: list[ImportItem] = Field(min_length=1, max_length=2000)
    group_ids: list[str] = Field(default_factory=list, max_length=200)


class Organize(BookIds):
    action: Literal['category', 'add', 'remove', 'move', 'clear', 'status']
    category_id: str | None = None
    group_ids: list[str] = Field(default_factory=list, max_length=200)
    source_group_id: str | None = None
    status: Literal['want', 'reading', 'read'] | None = None


class OrganizeUndo(Write):
    token: str = Field(min_length=1, max_length=100)


class GroupOrder(Write):
    ids: list[str] = Field(min_length=1)


class CategoryOrder(GroupOrder):
    parent_id: str | None = None


class MetadataItem(Contract):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=200)
    author: str = Field(max_length=200)
    expected_title: str
    expected_author: str
    apply_cover: bool = False
    expected_cover_sha256: str | None = None


class MetadataApply(Write):
    items: list[MetadataItem] = Field(min_length=1, max_length=2000)


class Update(Write):
    group_ids: list[str] | None = Field(default=None, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    author: str = Field(default='', max_length=200)
    category_id: str | None = None
    status: Literal['want', 'reading', 'read'] = 'want'
    assistant_mode: Literal['study', 'fiction'] | None = None
    assistant_preferences: str | None = Field(default=None, max_length=4000)


class GroupWrite(Write):
    name: str = Field(min_length=1, max_length=100)


class GroupMembers(Write):
    book_ids: list[str] = Field(min_length=1, max_length=2000)
    action: Literal['add', 'remove']


class GroupBatchMembers(GroupMembers):
    group_ids: list[str] = Field(min_length=1, max_length=200)


class State(Write):
    request_id: str | None = Field(default=None, min_length=1, max_length=100)
    chapter: int = Field(default=0, ge=0)
    offset: int = Field(default=0, ge=0)
    chapter_length: int = Field(default=0, ge=0, le=100_000_000)
    session_id: str | None = Field(default=None, min_length=1, max_length=100)
    page: int = Field(default=1, ge=1)
    zoom: float = Field(default=1, ge=0.25, le=4, allow_inf_nan=False)
    scroll: float = Field(default=0, ge=0, allow_inf_nan=False)
    duration_seconds: int = Field(default=0, ge=0, le=60)


class Bookmark(Write):
    chapter: int = Field(ge=0)
    offset: int = Field(ge=0)
    title: str = Field(default='', max_length=200)


class AnnotationEdit(Write):
    body: str = Field(max_length=100_000)


class Annotation(Write):
    request_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$')
    chapter: int = Field(ge=0)
    offset: int = Field(ge=0)
    quote: str = Field(min_length=1, max_length=20_000)
    body: str = Field(default='', max_length=100_000)


class Font(Write):
    path: str = Field(min_length=1, max_length=32767)


class Cover(Write):
    path: str = Field(min_length=1, max_length=32767)


class InterfaceFont(Write):
    font_id: str | None = Field(default=None, max_length=100)


class Settings(Write):
    book_id: str | None = None
    settings: dict[str, Any]
