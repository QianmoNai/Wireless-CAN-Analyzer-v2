"""Keep the BLE NETWORK status fallback inside the fixed ATT budget."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'firmware/main/network_link.c').read_text(encoding='utf-8')


def test_compact_fallback_is_bounded_and_public_only():
    start = SOURCE.index('/* NETWORK GATT has a fixed ATT resource budget.')
    end = SOURCE.index('xSemaphoreGive(lock);', start)
    block = SOURCE[start:end]
    assert '"fp"' not in block and '"token"' not in block
    assert '%.15s' in block and '%.64s' in block and '%.12s' in block
    # Worst-case bounded values, matching the C format's precision limits.
    rendered = (
        '{"state":255,"error":255,"busy":false,"mode":255,'
        '"ip":"' + '9' * 15 + '","ssid":"' + 'f' * 64 + '",'
        '"id":"' + 'f' * 12 + '","port":32323}'
    )
    assert len(rendered.encode('ascii')) + 1 < 512


if __name__ == '__main__':
    test_compact_fallback_is_bounded_and_public_only()
    print('NETWORK status compact fallback: bounded public response PASS')
