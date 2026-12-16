import importlib.util
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/vps-m6-encrypted-k3s-snapshot.py"
spec = importlib.util.spec_from_file_location("snapshot", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@unittest.skipUnless(Path('/dev/shm').is_dir() and shutil.which('gpg'), 'Linux tmpfs and GPG required')
class EncryptedSnapshotTests(unittest.TestCase):
    def test_restore_and_refusals(self):
        with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
            root = Path(tmp)
            private = root / 'private'
            public = root / 'public'
            private.mkdir(mode=0o700)
            public.mkdir(mode=0o700)
            base = ['gpg', '--homedir', str(private), '--batch', '--pinentry-mode', 'loopback', '--passphrase', '']
            subprocess.run(base + ['--quick-generate-key', 'M6 test', 'ed25519', 'cert', '0'], check=True, capture_output=True)
            listing = subprocess.check_output(base + ['--with-colons', '--list-keys'], stderr=subprocess.DEVNULL).decode()
            fingerprint = next(x.split(':')[9] for x in listing.splitlines() if x.startswith('fpr:'))
            subprocess.run(base + ['--quick-add-key', fingerprint, 'cv25519', 'encr', '0'], check=True, capture_output=True)
            exported = subprocess.check_output(base + ['--export', fingerprint])
            subprocess.run(['gpg', '--homedir', str(public), '--batch', '--import'], input=exported, check=True, capture_output=True)
            source = root / 'source.db'
            with sqlite3.connect(source) as db:
                db.execute('create table kine(id integer)')
                db.execute('insert into kine values (42)')
            output = root / 'snapshot.gpg'
            module.snapshot(source, output, public, fingerprint, root)
            restored = subprocess.check_output(base + ['--decrypt', str(output)], stderr=subprocess.DEVNULL)
            (root / 'restored.db').write_bytes(restored)
            with sqlite3.connect(root / 'restored.db') as db:
                self.assertEqual(db.execute('select id from kine').fetchone(), (42,))
            with self.assertRaises(FileExistsError):
                module.snapshot(source, output, public, fingerprint, root)
            with self.assertRaises(ValueError):
                module.snapshot(source, root / 'refused', private, fingerprint, root)
            shared = root / 'shared'
            shared.mkdir(mode=0o755)
            with self.assertRaises(ValueError):
                module.snapshot(source, root / 'refused', public, fingerprint, shared)


if __name__ == '__main__':
    unittest.main()
