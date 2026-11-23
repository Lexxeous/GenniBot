"""Release checks for dashboard security and service configuration."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from dashboard import register_dashboard
from store import KEYS, Store
from cogs.server_status import validate_config


class Bot:
    discord_connected = False

    def get_cog(self, name):
        return None


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / 'settings.db')
        self.store.create_admin('admin', 'correct-password')
        app = web.Application()
        register_dashboard(app, Bot(), self.store, KEYS)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.origin = str(self.client.make_url('/')).rstrip('/')
        response = await self.client.post('/api/login', json={'username': 'admin', 'password': 'correct-password'}, headers={'Origin': self.origin})
        self.auth = response.cookies['genni_session'].value
        self.client.session.cookie_jar.clear()

    async def asyncTearDown(self):
        await self.client.close()
        self.store.db.close()
        self.temp.cleanup()

    async def test_authentication_origin_and_secret_redaction(self):
        self.store.save({}, 'do-not-return-this-token')
        response = await self.client.get('/api/status')
        self.assertEqual(response.status, 401)
        self.assertEqual(response.headers['X-Frame-Options'], 'DENY')
        response = await self.client.get('/api/status', headers={'Cookie': 'genni_session=' + self.auth})
        self.assertEqual(response.status, 200)
        self.assertNotIn('do-not-return-this-token', await response.text())
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        response = await self.client.post('/api/theme', json={'theme': 'light'},
                                          headers={'Cookie': 'genni_session=' + self.auth, 'Origin': 'http://attacker.test'})
        self.assertEqual(response.status, 403)
        self.assertEqual(self.store.ui_theme(), 'dark')
        response = await self.client.post('/api/theme', json={'theme': 'light'},
                                          headers={'Cookie': 'genni_session=' + self.auth, 'Origin': self.origin})
        self.assertEqual(response.status, 200)
        self.assertEqual(self.store.ui_theme(), 'light')

    async def test_channel_names_and_logo_are_available(self):
        cog = SimpleNamespace(counts={'123': 7}, channel_names={'123': 'general'},
                              last_pass=None, next_pass=None, pass_error=None)
        app = web.Application()
        bot = Bot()
        bot.get_cog = lambda name: cog
        register_dashboard(app, bot, self.store, KEYS)
        client = TestClient(TestServer(app))
        await client.start_server()
        try:
            origin = str(client.make_url('/')).rstrip('/')
            login = await client.post('/api/login', json={'username': 'admin', 'password': 'correct-password'}, headers={'Origin': origin})
            auth = login.cookies['genni_session'].value
            response = await client.get('/api/status', headers={'Cookie': 'genni_session=' + auth})
            data = await response.json()
            self.assertEqual(data['channel_names'], {'123': 'general'})
            self.assertEqual(data['counts'], {'123': 7})
            response = await client.get('/favicon.png')
            self.assertEqual(response.status, 200)
            self.assertEqual(response.content_type, 'image/png')
        finally:
            await client.close()

    async def test_repeated_failed_login_is_limited(self):
        for _ in range(5):
            response = await self.client.post('/api/login', json={'username': 'admin', 'password': 'wrong-password'}, headers={'Origin': self.origin})
            self.assertEqual(response.status, 401)
        response = await self.client.post('/api/login', json={'username': 'admin', 'password': 'wrong-password'}, headers={'Origin': self.origin})
        self.assertEqual(response.status, 429)

    async def test_account_photo_password_and_logout(self):
        headers = {'Cookie': 'genni_session=' + self.auth, 'Origin': self.origin}
        other = await self.client.post('/api/login', json={'username': 'admin', 'password': 'correct-password'}, headers={'Origin': self.origin})
        other_headers = {'Cookie': 'genni_session=' + other.cookies['genni_session'].value}
        self.client.session.cookie_jar.clear()
        payload = {'first_name': 'Alex', 'last_name': 'Gibson', 'email': 'alex@example.com',
                   'photo': 'data:image/png;base64,iVBORw0KGgo=', 'current_password': 'correct-password',
                   'new_password': 'replacement-password', 'remove_photo': False}
        invalid = dict(payload, current_password='wrong-password')
        self.assertEqual((await self.client.post('/api/account', json=invalid, headers=headers)).status, 400)
        self.assertEqual(self.store.profile()['first_name'], '')
        response = await self.client.post('/api/account', json=payload, headers=headers)
        self.assertEqual(response.status, 200)
        self.assertTrue((await response.json())['has_photo'])
        self.assertFalse(self.store.authenticate('admin', 'correct-password'))
        self.assertTrue(self.store.authenticate('admin', 'replacement-password'))
        self.assertEqual((await self.client.get('/api/account', headers=other_headers)).status, 401)
        response = await self.client.get('/api/account/photo', headers=headers)
        self.assertEqual(await response.read(), b'\x89PNG\r\n\x1a\n')
        response = await self.client.post('/api/logout', json={}, headers=headers)
        self.assertEqual(response.status, 200)
        self.assertEqual((await self.client.get('/api/account', headers=headers)).status, 401)
        self.assertEqual(self.store.profile()['first_name'], 'Alex')
        reopened = Store(Path(self.temp.name) / 'settings.db')
        try:
            self.assertEqual(reopened.profile()['email'], 'alex@example.com')
            self.assertIsNotNone(reopened.photo())
            self.assertTrue(reopened.authenticate('admin', 'replacement-password'))
        finally:
            reopened.db.close()

    def test_invalid_initial_json_keeps_dashboard_available(self):
        path = Path(self.temp.name) / 'status.json'
        path.write_text('{ invalid')
        self.store.import_status_config(path)
        self.assertEqual(self.store.status_config(), '')
        self.assertEqual(os.stat(Path(self.temp.name) / 'settings.db').st_mode & 0o777, 0o600)


class PersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_setup_and_token_survive_reopening_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data' / 'genni-bot.db'
            store = Store(path)
            app = web.Application()
            register_dashboard(app, Bot(), store, KEYS)
            client = TestClient(TestServer(app))
            await client.start_server()
            origin = str(client.make_url('/')).rstrip('/')
            response = await client.post('/api/setup', json={'username': 'admin', 'password': 'correct-password'}, headers={'Origin': origin})
            self.assertEqual(response.status, 200)
            settings = dict.fromkeys(KEYS, '')
            settings.update(LOG_LEVEL='INFO', AUTO_DELETE_IGNORE_BOTS='true',
                            AUTO_DELETE_IGNORE_REACTIONS='false', AUTO_DELETE_DELAY_SECONDS='300',
                            STATUS_CONFIG='/app/data/status_config.json', DISCORD_TOKEN='test-token', STATUS_CONFIG_JSON='')
            response = await client.post('/api/login', json={'username': 'admin', 'password': 'correct-password'}, headers={'Origin': origin})
            auth = response.cookies['genni_session'].value
            response = await client.post('/api/settings', json=settings, headers={'Origin': origin, 'Cookie': 'genni_session=' + auth})
            self.assertEqual(response.status, 200)
            await client.close()
            store.db.close()

            store = Store(path)
            app = web.Application()
            register_dashboard(app, Bot(), store, KEYS)
            client = TestClient(TestServer(app))
            await client.start_server()
            try:
                response = await client.get('/')
                self.assertEqual(response.status, 200)
                self.assertIn('Sign in to Genni Bot', await response.text())
                response = await client.post('/api/login', json={'username': 'admin', 'password': 'correct-password'}, headers={'Origin': str(client.make_url('/')).rstrip('/')})
                auth = response.cookies['genni_session'].value
                response = await client.get('/api/status', headers={'Cookie': 'genni_session=' + auth})
                data = await response.json()
                self.assertTrue(data['token_set'])
                self.assertNotIn('test-token', str(data))
                self.assertEqual(store.token(), 'test-token')
                store.save({}, '')
                self.assertEqual(store.token(), 'test-token')
            finally:
                await client.close()
                store.db.close()


class TokenSecretTests(unittest.IsolatedAsyncioTestCase):
    async def test_secret_precedence_fallback_and_status_redaction(self):
        with tempfile.TemporaryDirectory() as directory:
            secret = Path(directory) / 'discord-token'
            with patch.dict(os.environ, {'DISCORD_TOKEN_FILE': str(secret)}):
                store = Store(Path(directory) / 'settings.db')
                store.create_admin('admin', 'correct-password')
                store.save({}, 'dashboard-token')
                self.assertEqual(store.token_source(), ('dashboard-token', 'settings'))
                secret.write_text('file-token\n')
                self.assertEqual(store.token_source(), ('file-token', 'file'))
                app = web.Application()
                register_dashboard(app, Bot(), store, KEYS)
                client = TestClient(TestServer(app))
                await client.start_server()
                origin = str(client.make_url('/')).rstrip('/')
                response = await client.post('/api/login', json={'username': 'admin', 'password': 'correct-password'}, headers={'Origin': origin})
                auth = response.cookies['genni_session'].value
                try:
                    response = await client.get('/api/status', headers={'Cookie': 'genni_session=' + auth})
                    data = await response.json()
                    self.assertTrue(data['token_set'])
                    self.assertEqual(data['token_source'], 'file')
                    self.assertNotIn('file-token', str(data))
                    self.assertNotIn('dashboard-token', str(data))
                    secret.write_text('  \n')
                    with self.assertRaises(ValueError):
                        store.token()
                    response = await client.get('/api/status', headers={'Cookie': 'genni_session=' + auth})
                    self.assertEqual((await response.json())['token_source'], 'file_error')
                    secret.unlink()
                    self.assertEqual(store.token_source(), ('dashboard-token', 'settings'))
                finally:
                    await client.close()
                    store.db.close()


class ConfigTests(unittest.TestCase):
    def config(self):
        return {'settings': {'timeout_seconds': 5},
                'services': {'one': {'display_name': 'One', 'technical_name': 'One',
                                     'url': 'http://localhost:1234/ping',
                                     'expected_statuses': [200], 'enabled': True}},
                'public_status': [{'name': 'One', 'mode': 'all', 'services': ['one']}]}

    def test_valid_configuration(self):
        validate_config(self.config())

    def test_invalid_configuration_rejected(self):
        cases = []
        for key, value in [('url', 'http://user:password@host/'), ('url', 'ftp://host/'),
                           ('enabled', 'false'), ('expected_statuses', [True])]:
            config = self.config()
            config['services']['one'][key] = value
            cases.append(config)
        config = self.config(); config['settings']['timeout_seconds'] = -1; cases.append(config)
        config = self.config(); config['public_status'][0]['services'] = [{}]; cases.append(config)
        for config in cases:
            with self.subTest(config=json.dumps(config)):
                with self.assertRaises(RuntimeError):
                    validate_config(config)

if __name__ == '__main__':
    unittest.main()
