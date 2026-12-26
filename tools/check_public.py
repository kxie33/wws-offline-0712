"""Check staged paths and blobs before the first push and in pull requests."""
import re
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MODULE_TREES = {
    'client_mods/0.7.12.0/gui/lobby/moduletree/PJSB700.xml': 'AHSE',
    'client_mods/0.7.12.0/gui/lobby/moduletree/PJSB701.xml': 'AHSE',
    'client_mods/0.7.12.0/gui/lobby/moduletree/PJSC718.xml': 'AHTSE',
}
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


def valid_module_tree(data, slots):
    """Only stand-alone, single-row ARP module trees belong in this checkout."""
    if b'<!' in data or b'<?' in data or b'&' in data or b'\x00' in data:
        return False
    try:
        root = ET.fromstring(data.decode('utf-8-sig'))
    except (ET.ParseError, UnicodeError):
        return False
    if root.tag != 'module_tree' or [node.tag for node in root] != ['arrows', 'modules', 'ships']:
        return False
    if any(node.attrib for node in (root, *root)) or len(root[0]) or len(root[2]):
        return False
    if any((node.text or '').strip() or (node.tail or '').strip() for node in root.iter()):
        return False
    modules = root[1]
    if len(modules) != len(slots):
        return False
    for column, (module, slot) in enumerate(zip(modules, slots)):
        name = module.get('name', '')
        if (module.tag != 'module' or len(module) or
                not re.fullmatch(r'PJU' + slot + r'[0-9]{3}_[A-Za-z0-9_]+', name) or
                module.attrib != {'name': name, 'x': str(column), 'y': '0'}):
            return False
    return True


def check():
    entries = subprocess.check_output(['git', 'ls-files', '--stage', '-z'], cwd=ROOT).split(b'\0')
    errors = []
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as git:
        for entry in filter(None, entries):
            metadata, raw_name = entry.split(b'\t', 1)
            mode, oid, stage = metadata.split()
            name = raw_name.decode('utf-8')
            slots = MODULE_TREES.get(name)
            if (mode not in (b'100644', b'100755') or stage != b'0' or
                    not (slots or ALLOWED.fullmatch(name))):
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
                if slots and not valid_module_tree(data, slots):
                    errors.append((name, 'invalid standalone ARP module tree'))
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
