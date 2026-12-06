#!/usr/bin/env python3
"""Exercise the inherited stock launcher with both deployment config files."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

engine, image = sys.argv[1:]
root = Path(__file__).resolve().parents[1]
(root / '.engineering').mkdir(exist_ok=True)


def run(*args, check=True):
    return subprocess.run([engine, *args], check=check, text=True, capture_output=True)


with tempfile.TemporaryDirectory(dir=root / '.engineering') as directory:
    path = Path(directory)
    path.chmod(0o755)
    config = {
        'server_name': 'test', 'report_stats': False, 'trusted_key_servers': [],
        'signing_key_path': '/data/signing.key', 'pid_file': '/tmp/homeserver.pid',
        'database': {'name': 'sqlite3', 'args': {'database': '/data/test.db'}},
        'media_store_path': '/data/media',
        'listeners': [{'port': 8008, 'type': 'http', 'tls': False,
                       'bind_addresses': ['127.0.0.1'], 'resources': [{'names': ['client']}]}],
        'modules': [{'module': 'tc_controller.TcController', 'config': {
            'cashier_internal_url': 'http://127.0.0.1:8090',
            'pending_deletion_journal_path': '/data/tc_pending_deletions.jsonl',
        }}],
    }
    (path / 'homeserver.yaml').write_text(json.dumps(config))
    (path / 'secrets.json').write_text(json.dumps({'macaroon_secret_key': 'test-only'}))
    for child in path.iterdir():
        child.chmod(0o644)
    for valid_token in (False, True):
        name = 'synapse-startup-' + uuid.uuid4().hex[:12]
        args = ['run', '--detach', '--name', name, '--network', 'none', '--read-only',
                '--user', '991:991', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                '--tmpfs', '/tmp:rw,mode=1777', '--tmpfs', '/data:rw,mode=1777',
                '-v', f'{path}/homeserver.yaml:/homeserver.yaml:ro',
                '-v', f'{path}/secrets.json:/secrets.json:ro']
        if valid_token:
            args += ['-e', 'CASHIER_SYNAPSE_TOKEN=' + 'c' * 64]
        args += [image, 'run', '-c', '/homeserver.yaml', '-c', '/secrets.json']
        try:
            run(*args)
            if not valid_token:
                status = run('wait', name).stdout.strip()
                logs = run('logs', name)
                assert status != '0', status
                assert 'CASHIER_SYNAPSE_TOKEN must be 64 lowercase hexadecimal characters' in logs.stdout + logs.stderr
                print('Startup without required controller credential rejected', flush=True)
                continue
            for _ in range(60):
                result = run('exec', name, 'curl', '-fSs', 'http://127.0.0.1:8008/health', check=False)
                if result.returncode == 0:
                    break
                assert run('inspect', name, '--format', '{{.State.Running}}').stdout.strip() == 'true'
                time.sleep(1)
            else:
                raise AssertionError('Synapse did not become healthy within 60 seconds')
            result = run('exec', name, 'curl', '-fSs', 'http://127.0.0.1:8008/_matrix/client/versions')
            assert 'versions' in json.loads(result.stdout)
            print('Stock /start.py run -c /homeserver.yaml -c /secrets.json: healthy with tc_controller configured', flush=True)
            run('stop', '--time', '15', name)
            assert run('inspect', name, '--format', '{{.State.ExitCode}}').stdout.strip() == '0'
        except Exception:
            logs = run('logs', name, check=False)
            print(logs.stdout + logs.stderr, file=sys.stderr)
            raise
        finally:
            result = run('rm', '--force', name, check=False)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
