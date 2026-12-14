import json, os, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from version import PATTERN, validate
TOKEN = re.compile(r'(?<![\w.])v?(' + PATTERN + r')(?![\w.+-])')


def detect(event):
    ref = event.get('ref', '')
    if event.get('deleted'):
        return ''
    if ref.startswith('refs/tags/'):
        tag = ref.removeprefix('refs/tags/')
        match = re.fullmatch(r'v?(' + PATTERN + r')', tag)
        return validate(match.group(1)) if match else ''

    messages = [c.get('message', '') for c in event.get('commits', [])]
    head = (event.get('head_commit') or {}).get('message', '')
    if head and (not messages or messages[-1] != head):
        messages.append(head)
    for message in reversed(messages):
        found = list(dict.fromkeys(TOKEN.findall(message)))
        if len(found) > 1:
            raise ValueError('Ambiguous release commit: use a single X.Y.Z version')
        if found:
            return validate(found[0])
    return ''


def main():
    version = detect(json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text(encoding='utf-8')))
    if version:
        (ROOT.parent / 'VERSION').write_text(version + '\n', encoding='ascii')
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
        f.write('version=' + version + '\n')
    print('Release version:', version or 'none (compile-only CI)')


if __name__ == '__main__':
    main()
