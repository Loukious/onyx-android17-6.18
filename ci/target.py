"""The kernel line this repository tracks. Every version check and file name derives from it."""
import json
from pathlib import Path
import re

TRACK = json.loads((Path(__file__).resolve().parent / 'upstream.json').read_text())
BRANCH = TRACK['branch']
_MATCH = re.fullmatch(r'android([0-9]+)-([0-9]+\.[0-9]+)-lts', BRANCH)
if not _MATCH or TRACK['source_branch'] != BRANCH:
    raise ValueError('The tracked branch must be one androidNN-X.Y-lts kernel line')
ANDROID, KERNEL = _MATCH.groups()
KMI_BRANCH = f'android{ANDROID}-{KERNEL}'
VERSION = re.escape(KERNEL) + r'\.\d+'
KERNEL_RELEASE = VERSION + rf'-android{ANDROID}-\d+-[A-Za-z0-9.-]+'
TAG = rf'gki-{VERSION}-s[0-9a-f]{{12}}-k[0-9a-f]{{12}}'
CANDIDATE = rf'upstream/{re.escape(BRANCH)}-[0-9a-f]{{12}}-[0-9a-f]{{12}}'
