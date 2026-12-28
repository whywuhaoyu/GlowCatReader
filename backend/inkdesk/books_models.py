"""书籍与阅读器的本机接口参数。"""
from typing import Annotated, Any, Literal
from pydantic import Field
from .models import Contract


class Write(Contract):
    generation: str = Field(min_length=1, max_length=100)


class BookIds(Write):
    book_ids: list[str] = Field(min_length=1, max_length=2000)


class IndexScope(Write):
    book_ids: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(min_length=1, max_length=20000)


class IndexBuild(IndexScope):
    rebuild: bool = False


class IndexQuery(IndexScope):
    query: str = Field(min_length=1, max_length=500)


class IndexControl(Write):
    action: Literal['status', 'pause', 'resume', 'cancel', 'clear']


class JournalEntry(Write):
    action: Literal['reread', 'review']
    entry_id: str = Field(min_length=1, max_length=100)
    updated_at: str = Field(max_length=100)


class Almanac(Write):
    book_ids: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(default_factory=list, max_length=20000)
    comic_ids: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(default_factory=list, max_length=20000)


class Notebook(Write):
    kind: Literal['bookmark', 'annotation'] | None = None
    book_ids: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(default_factory=list, max_length=20000)
    comic_ids: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(default_factory=list, max_length=20000)
    query: str = Field(default='', max_length=500)
    start: int = Field(default=0, ge=0)
    size: int = Field(default=100, ge=1, le=200)


class NoteSelection(Write):
    book_ids: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(min_length=1, max_length=5000)
    start: int = Field(default=0, ge=0)
    size: int = Field(default=40, ge=1, le=100)
    query: str = Field(default='', max_length=500)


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
    repair_id: str | None = Field(default=None, min_length=1, max_length=100)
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
    # 仅传本次确认的活跃秒，用于离线重放及跨本机零点的日统计，不保存逐秒记录。
    active_seconds: list[Annotated[int, Field(strict=True, ge=0, le=253402214399)]] | None = Field(default=None, max_length=60)


class LocalState(State):
    # 旧版待确认请求没有基准版本，只允许识别已有回执或由读者核对。
    base_revision: int | None = Field(default=None, ge=0, strict=True)
    # 已绘制 PDF 纸面上的横向中心、纵向起点。旧进度按 scroll 像素恢复。
    pdf_x: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False, strict=True)
    pdf_y: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False, strict=True)


class Bookmark(Write):
    chapter: int = Field(ge=0)
    offset: int = Field(ge=0)
    title: str = Field(default='', max_length=200)


class ImageAnchor(Contract):
    # 章节中的出现顺序从零开始，同一资源在不同位置可以分别建签。
    index: int = Field(ge=0, strict=True)
    y: float = Field(ge=0, le=1, allow_inf_nan=False, strict=True)
    scroll: float = Field(ge=0, le=1, allow_inf_nan=False, strict=True)


class LocalBookmark(Bookmark):
    image_anchor: ImageAnchor | None = None


class AnnotationEdit(Write):
    body: str = Field(max_length=100_000)


class Annotation(Write):
    request_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$')
    chapter: int = Field(ge=0)
    offset: int = Field(ge=0)
    quote: str = Field(min_length=1, max_length=20_000)
    body: str = Field(default='', max_length=100_000)


class PdfAnchor(Contract):
    occurrence: int = Field(ge=0, strict=True)
    before: str = Field(max_length=40)
    after: str = Field(max_length=40)


class LocalAnnotation(Annotation):
    pdf_anchor: PdfAnchor | None = None


class PdfAnchorEdit(Write):
    offset: int = Field(ge=0, strict=True)
    pdf_anchor: PdfAnchor


class Font(Write):
    path: str = Field(min_length=1, max_length=32767)


class RestoreCover(Write):
    expected_cover_sha256: str | None = Field(pattern='^[0-9a-f]{64}$')


class Cover(Write):
    path: str = Field(min_length=1, max_length=32767)
    # 旧客户端直接提交。新客户端确认过预览后，核对待选图片和待替换的封面。
    sha256: str | None = Field(default=None, pattern='^[0-9a-f]{64}$')
    expected_cover_sha256: str | None = Field(default=None, pattern='^[0-9a-f]{64}$')


class InterfaceFont(Write):
    font_id: str | None = Field(default=None, max_length=100)


class Settings(Write):
    book_id: str | None = None
    settings: dict[str, Any]
