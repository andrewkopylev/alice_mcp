import subprocess
import tempfile
import unittest
import venv
from pathlib import Path
from unittest.mock import patch

import install
import pair


class InstallerTests(unittest.TestCase):
    def test_missing_pip(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / '.venv'
            py = env / install.PY.relative_to(install.ENV)
            venv.create(env, with_pip=False)
            cmd = [py, '-I', '-m', 'pip', '--version']
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            with patch.multiple(install, ENV=env, PY=py):
                install.prepare_env()
                install.prepare_env()
            subprocess.run(cmd, check=True)

    @patch('pair.time.sleep')
    @patch('pair.Zeroconf')
    @patch('pair.ServiceBrowser')
    @patch('pair.fingerprint', return_value='test')
    def test_one_station(self, fingerprint, browser, zc, sleep):
        def discover(z, kind, handlers):
            handlers[0](z, kind, 'station', pair.ServiceStateChange.Added)
            return browser.return_value
        browser.side_effect = discover
        info = zc.return_value.__enter__.return_value.get_service_info.return_value
        info.properties = {b'deviceId': b'1', b'platform': b'yandexmini'}
        info.parsed_addresses.return_value = ['192.0.2.1']
        with tempfile.TemporaryDirectory() as tmp, patch.object(pair, 'CONFIG', Path(tmp)/'test.json'), patch('builtins.input', side_effect=['y']) as answer:
            pair.main()
            self.assertEqual(answer.call_count, 1)
            self.assertEqual(pair.load_config()['default'], 'Станция Мини')

    def test_confirm(self):
        with patch('builtins.input', return_value=''):
            self.assertFalse(pair.confirm('remove', default=False))
        for answer in ['', 'Y', ' yes ', 'д', 'ДА']:
            with patch('builtins.input', side_effect=['?', answer]):
                self.assertTrue(pair.confirm('test'))
        for answer in ['N', 'нет']:
            with patch('builtins.input', return_value=answer):
                self.assertFalse(pair.confirm('test'))
