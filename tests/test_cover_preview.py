"""本地图片预览不写书库，确认时同时核对原图与所选图片。"""
import base64
import hashlib
import io
import unittest

from PIL import Image, PngImagePlugin

import test_recovery


class CoverPreviewTests(unittest.TestCase):
    def setUp(self):
        self.api = test_recovery.RecoveryTests()
        self.addCleanup(self.api.doCleanups)
        self.api.setUp()
        self.book = self.api.book()
        self.path = self.api.root / '所选图片.png'
        info = PngImagePlugin.PngInfo()
        info.add_text('Comment', 'PRIVATE_PICTURE_NOTE')
        Image.new('RGB', (900, 1200), 'teal').save(self.path, pnginfo=info)
        self.cover = self.book + '/cover'

    def test_cover_undo_redo_checks_generation_contents_and_revision(self):
        first = self.api.send(self.cover, path=str(self.path))
        original = self.path.read_bytes()
        second_path = self.api.root / '第二张图片.png'
        Image.new('RGB', (130, 200), 'olive').save(second_path)
        second = self.api.send(self.cover, path=str(second_path))
        self.assertTrue(second['cover_previous'])
        restore = self.cover + '/restore'
        self.assertFalse(self.api.post(restore, expected_cover_sha256=first['cover_sha256']).is_success)
        self.assertFalse(self.api.post(restore, expected_cover_sha256=second['cover_sha256'],
                                       generation='expired').is_success)
        self.assertEqual(self.api.client.get('/api' + self.cover).content, second_path.read_bytes())
        self.api.send(restore, expected_cover_sha256=second['cover_sha256'])
        self.assertEqual(self.api.client.get('/api' + self.cover).content, original)
        self.api.send(restore, expected_cover_sha256=first['cover_sha256'])
        self.assertEqual(self.api.client.get('/api' + self.cover).content, second_path.read_bytes())
        self.assertEqual(self.path.read_bytes(), original)

    def test_health_check_handles_broken_cover_without_mutating_book(self):
        self.api.send(self.cover, path=str(self.path))
        before = self.api.get(self.book)
        selection = {'book_ids': [before['id']]}
        self.assertFalse(self.api.post('/books/health', generation='stale', **selection).is_success)
        self.assertEqual(self.api.send('/books/health', **selection)['items'][0]['issues'], [])
        stored = next((self.api.store.directory / 'assets' / 'covers').rglob('*.png'))
        stored.write_bytes(b'bad cover')
        self.assertIn('封面缺失或已损坏', self.api.send('/books/health', **selection)['items'][0]['issues'])
        self.assertEqual(self.api.get(self.book), before)
        self.assertEqual(stored.read_bytes(), b'bad cover')

    def test_preview_is_small_and_read_only(self):
        original = self.api.get(self.book)
        response = self.api.post(self.cover + '/preview', path=str(self.path))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        item = response.json()
        self.assertEqual(item['sha256'], hashlib.sha256(self.path.read_bytes()).hexdigest())
        raw = base64.b64decode(item['preview'].split(',')[1])
        with Image.open(io.BytesIO(raw)) as image:
            self.assertEqual(image.size, (480, 640))
        self.assertNotIn(b'PRIVATE_PICTURE_NOTE', raw)
        self.assertNotIn(self.path.name, response.text)
        self.assertEqual(self.api.get(self.book), original)
        self.assertFalse((self.api.store.directory / 'assets' / 'covers').exists())
        saved = self.api.send(self.cover, path=str(self.path), sha256=item['sha256'])
        self.assertEqual(saved['cover_sha256'], item['sha256'])
        self.assertEqual(self.api.client.get('/api' + self.cover).content, self.path.read_bytes())

    def test_preview_rejects_damaged_files_and_stale_generation(self):
        url = self.cover + '/preview'
        self.assertEqual(self.api.post(url, path=str(self.path), generation='old').status_code, 400)
        self.path.write_bytes(b'not an image')
        self.assertEqual(self.api.post(url, path=str(self.path)).status_code, 400)
        self.assertIsNone(self.api.get(self.book)['cover_url'])

    def test_binding_category_tracks_the_library_without_stale_copies(self):
        initial = self.api.get(self.book)
        self.assertEqual(initial['category'], '')
        category = self.api.send('/books/categories', name='历史')
        saved = self.api.send(self.book + '/update', title=initial['title'], author=initial['author'],
                              category_id=category['id'])
        self.assertEqual(saved['category'], '历史')
        route = '/books/categories/' + category['id']
        self.api.send(route + '/update', name='武侠')
        self.assertEqual(self.api.get('/books')['items'][0]['category'], '武侠')
        self.assertEqual(self.api.get(self.book)['category'], '武侠')
        self.api.send(self.book + '/update', title=initial['title'], author=initial['author'], category_id=None)
        self.api.send(route + '/delete')
        current = self.api.get(self.book)
        self.assertEqual(current['category'], '')
        self.assertIsNone(current['category_id'])

    def test_changes_to_either_image_cancel_replacement(self):
        before = self.api.send(self.cover + '/preview', path=str(self.path))
        Image.new('RGB', (20, 20), 'orange').save(self.path)
        self.assertEqual(self.api.post(self.cover, path=str(self.path), sha256=before['sha256']).status_code, 400)
        self.assertIsNone(self.api.get(self.book)['cover_url'])
        pending = self.api.send(self.cover + '/preview', path=str(self.path))
        other = self.api.root / '另一张.png'
        Image.new('RGB', (24, 32), 'navy').save(other)
        saved = self.api.send(self.cover, path=str(other))
        rejected = self.api.post(self.cover, path=str(self.path), sha256=pending['sha256'])
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(self.api.client.get('/api' + self.cover).content, other.read_bytes())
        replacement = self.api.send(self.cover, path=str(self.path), sha256=pending['sha256'],
                                    expected_cover_sha256=saved['cover_sha256'])
        self.assertEqual(replacement['cover_sha256'], pending['sha256'])
