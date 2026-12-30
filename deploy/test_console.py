import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).parent
console = runpy.run_path(str(ROOT / 'napcat-plus'))['main'].__globals__
IMAGE = 'ghcr.io/ljy2231/napcat-plus:v0.6.3'
INFO = {'Config': {'Image': IMAGE}, 'Id': 'cid', 'Image': 'image-id'}


def compose(port, dual=True):
    template = (ROOT / 'install.sh').read_text().split('render_compose() {\ncat <<EOF\n')[1].split('EOF\n')[0]
    ports = f'      - "0.0.0.0:{port}:6099"'
    if dual:
        ports += f'\n      - "[::]:{port}:6099"'
    return template.replace('${IMAGE}', IMAGE).replace('${PUBLISH}', ports).encode()


class ConsoleTests(unittest.TestCase):
    def test_ports(self):
        for dual in (True, False):
            self.assertEqual(console['change_port'](compose(6099, dual), IMAGE, 16100), compose(16100))
        for data in [compose(6099) + b'# custom', compose(6099).replace(b'0.0.0.0', b'127.0.0.1'),
                     compose(6099).replace(b'napcat-plus', b'napcat-plus-beta')]:
            with self.assertRaises(ValueError):
                console['change_port'](data, IMAGE, 16100)

    def test_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'compose.yaml'
            path.write_bytes(compose(16099))
            observed = []

            def docker(*args, **kwargs):
                if args[0] == 'image':
                    return INFO['Image']
                self.assertEqual(args[:5], ('compose', '-p', 'napcat-plus', '-f', str(path)))
                self.assertIn('never', args)
                observed.append(path.read_bytes())
                if len(observed) == 1:
                    raise OSError('port busy')

            with patch.dict(console, docker=docker, inspect_stable=lambda: INFO):
                with self.assertRaises(OSError):
                    console['apply_port'](path, INFO, 16100)
                self.assertEqual(observed, [compose(16100), compose(16099)])
                self.assertEqual(path.read_bytes(), compose(16099))
                console['apply_port'](path, INFO, 16100)
                self.assertEqual(path.read_bytes(), compose(16100))

    def test_foreign_project(self):
        info = dict(INFO, Name='/napcat-plus', Config={'Image': IMAGE, 'Labels': {
            'com.docker.compose.project': 'napcat-plus-beta', 'com.docker.compose.service': 'napcat'}})
        with patch.dict(console, docker=lambda *a, **kw: json.dumps([info])):
            with self.assertRaises(ValueError):
                console['inspect_stable']()

    def test_menu(self):
        actions = []
        info = dict(INFO, State={'Status': 'running'}, Config={'Env': []})
        with patch.dict(console, docker=lambda *args: actions.append(args), inspect_stable=lambda: info), \
                patch('builtins.input', side_effect=['1','2','3','4','y','5','y','0']):
            console['main']()
        self.assertEqual(actions, [('port', 'cid', '6099/tcp'), ('logs', '--tail', '80', 'cid'),
                                   ('start', 'cid'), ('stop', 'cid'), ('restart', 'cid')])


if __name__ == '__main__':
    unittest.main()
