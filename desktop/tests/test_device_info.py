"""Optional identity stays on the control lane in every transport/data mode."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from can_scope.engine import Channel
from can_scope.protocol import packet

IDENTITY=bytes([1,28,2,3,2,0,2,2,2,0,0,1,3,7,1,3,0xe8,3,0x88,0x13])


class DeviceInfoTests(unittest.IsolatedAsyncioTestCase):
    async def test_identity_passes_stalled_data_quiet_detail_and_uart(self):
        for mode in ('ble','wifi','usb'):
            for telemetry in range(4):
                for uart in (False,True):
                    with self.subTest(mode=mode,telemetry=telemetry,uart=uart):
                        events=[]
                        c=Channel(lambda *args:events.append(args))
                        c.ready=True;c.mode=mode;c.uart=uart;c.applied_mode=telemetry
                        c.receive(packet(19,a=1,x=65,token=1));c.flush_once()
                        c.receive(IDENTITY);c.flush_once()
                        self.assertEqual(events[-1][0],'packets')
                        self.assertEqual(events[-1][1]['items'][0]['hex'],IDENTITY.hex())
                        self.assertTrue(c.ui_pending and c.control_pending)
                        await c.disconnect()
                        self.assertFalse(c.controls or c.packets)


if __name__=='__main__':unittest.main()
