"""Activity result codes come only from RequestCodes, so no two features share one."""
from pathlib import Path
import re

SRC = Path(__file__).resolve().parents[1] / 'android/app/src/main/java/dev/qianmo/canview'
for name in ('MainActivity.java', 'AppUpdater.java'):
    text = (SRC / name).read_text()
    for call in re.findall(r'(?:startActivityForResult|requestPermissions)\((.*?)\);', text):
        code = call.rsplit(',', 1)[-1].strip()
        assert not re.fullmatch(r'\d+', code), f'{name}: literal request code {code}'
    for decl in re.findall(r'static final int ([^;]*);', text):
        for part in decl.split(','):
            key, _, value = part.partition('=')
            key = key.split()[-1]
            if re.search(r'(PICK|CONFIG|PERMISSION|ENABLE|SOURCES)$', key) and key != 'MAX_CONFIG_BYTES':
                assert value.strip().startswith('RequestCodes.'), f'{name}: {key} must alias RequestCodes'
print('PASS: Activity result codes are defined once in RequestCodes.')
