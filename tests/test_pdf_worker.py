"""PDF.js 模块必须以浏览器能执行的 JavaScript 类型返回。"""
import mimetypes
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from inkdesk.app import create_app


class PdfWorkerTest(unittest.TestCase):
    def test_worker_type_does_not_depend_on_system_file_associations(self):
        mimetypes.guess_type('index.html')
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            mimetypes.types_map, {'.mjs': 'application/octet-stream'}
        ):
            root = Path(tmp)
            assets = root / 'dist' / 'assets'
            assets.mkdir(parents=True)
            (assets / 'pdf.worker.min.mjs').write_bytes(b'export {}')
            with TestClient(create_app(root / 'data', root / 'dist')) as client:
                response = client.get('/assets/pdf.worker.min.mjs')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['content-type'].split(';')[0], 'text/javascript')
                self.assertEqual(response.content, b'export {}')
