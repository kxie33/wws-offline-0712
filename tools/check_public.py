"""Check staged paths and blobs before the first push and in pull requests."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = re.compile(r"""(?x)
    (?:LICENSE|\.gitignore|\.gitattributes|[\w.-]+\.md|Start[\w.-]+\.(?:cmd|ps1|vbs))
  | \.github/(?:ISSUE_TEMPLATE/[\w.-]+\.yml|workflows/[\w.-]+\.yml|PULL_REQUEST_TEMPLATE\.md)
  | docs/[\w./-]+\.md
  | server/(?:[\w.-]+\.py|port\.(?:css|js)|Cargo\.(?:toml|lock)|fixtures/account\.json
      |src/[\w./-]+\.rs|network/[\w.-]+\.(?:cs|ps1))
  | server/vendor/wg-toolkit-rs/(?:Cargo\.toml|LICENSE|README\.md|wg-toolkit/(?:Cargo\.toml|src/[\w./-]+\.rs))
  | tests/(?:[\w.-]+\.py|fixtures/hakuryu_orders\.json)
  | tools/(?:[\w.-]+\.(?:py|js|md|ps1)|supership_hud/[\w.-]+\.(?:py|as)
      |trainer_flash/(?:Main\.hx|Main\.py|README\.md|check_hud\.py|finish\.py|lesta/api/ModBase\.hx|panel\.hxml)
      |release/[\w.-]+\.(?:cs|manifest|py|ps1|txt))
""")
RULES = {
    'private key': rb'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----',
    'personal path': rb'(?i)[a-z]:[\\/]+users[\\/]+[a-z0-9_.-]+',
    'access token': rb'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|AKIA[0-9A-Z]{16})',
    'embedded URL credentials': rb'https?://[^/\s:@]+:[^/\s@]+@',
    'binary file': rb'\x00',
}


def check():
    entries = subprocess.check_output(['git', 'ls-files', '--stage', '-z'], cwd=ROOT).split(b'\0')
    errors = []
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as git:
        for entry in filter(None, entries):
            metadata, raw_name = entry.split(b'\t', 1)
            mode, oid, stage = metadata.split()
            name = raw_name.decode('utf-8')
            if mode not in (b'100644', b'100755') or stage != b'0' or not ALLOWED.fullmatch(name):
                errors.append((name, 'unexpected path, mode or merge state'))
                continue
            git.stdin.write(oid + b'\n')
            git.stdin.flush()
            _, kind, size = git.stdout.readline().split()
            if kind != b'blob':
                raise ValueError('Expected a Git blob')
            remaining = int(size)
            if remaining > 1024 * 1024:
                errors.append((name, 'file exceeds 1 MiB'))
                while remaining:
                    block = git.stdout.read(min(65536, remaining))
                    if not block:
                        raise EOFError(name)
                    remaining -= len(block)
            else:
                data = git.stdout.read(remaining)
                for reason, pattern in RULES.items():
                    if re.search(pattern, data):
                        errors.append((name, reason))
            if git.stdout.read(1) != b'\n':
                raise ValueError('Unexpected git cat-file response')
        git.stdin.close()
    for path, reason in errors:
        print('%s: %s' % (path, reason), file=sys.stderr)
    print('Checked %d files, %d findings.' % (len(entries) - 1, len(errors)))
    return bool(errors or git.returncode)


if __name__ == '__main__':
    sys.exit(check())
