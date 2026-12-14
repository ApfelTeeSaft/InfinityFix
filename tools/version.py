import re
from pathlib import Path
PATTERN = r'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)'


def validate(value):
    if len(value) > 32 or not re.fullmatch(PATTERN, value):
        raise ValueError('Expected a stable semantic version X.Y.Z')
    return value


VERSION = validate((Path(__file__).resolve().parents[1] / 'VERSION').read_text(encoding='ascii').strip())
