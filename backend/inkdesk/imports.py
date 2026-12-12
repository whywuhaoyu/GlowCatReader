"""阅读与漫画共用同一个 PDF 渲染锁。"""
import threading
import pypdfium2 as pdfium

PDF_LOCK = threading.RLock()
