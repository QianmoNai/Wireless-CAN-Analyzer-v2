import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_scope.protocol import ble_pairing_command, ble_pairing_status, setting_command


class PairingSettingsTests(unittest.TestCase):
    def test_command_is_new_v1_extension_and_strict(self):
        packet = ble_pairing_command(1, 0x1234)
        self.assertEqual(packet[:4], bytes((1, 0x1f, 1, 0)))
        self.assertEqual(setting_command(packet.hex()), packet)
        with self.assertRaises(ValueError):
            ble_pairing_command(9)

    def test_status_decodes_bounded_public_fields(self):
        packet = bytearray(20)
        packet[:4] = bytes((1, 25, 0, 1))
        packet[4:8] = (314159).to_bytes(4, 'little')
        packet[8:12] = (60).to_bytes(4, 'little')
        packet[16:20] = (7).to_bytes(4, 'little')
        self.assertEqual(ble_pairing_status(bytes(packet)),
                         dict(status=0, active=True, passkey=314159, remaining=60, token=7))


if __name__ == '__main__':
    unittest.main()
