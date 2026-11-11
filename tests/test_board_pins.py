"""Check production pin definitions against independently extracted EDA evidence."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
evidence = json.loads((ROOT/'hardware/v2-schematic-netlist.json').read_text())
pins = evidence['pins']
assert evidence['sheet_ticket'] == 38950 and not evidence['pcb_named_net_mismatches']

def pin(ref, number):
    return next(p for p in pins if p['ref'] == ref and p['pin'] == str(number))

mcu = {}
for p in pins:
    if p['ref'] != 'U1':
        continue
    name = p['name'].removeprefix('TX').removeprefix('RX')
    if name.isdecimal():
        for net in p['nets']:
            mcu[net] = int(name)

mapping = {'BOARD_CAN1_TX': 'CAN1TX', 'BOARD_CAN1_RX': 'CAN1RX',
           'BOARD_CAN2_TX': 'CAN2TX', 'BOARD_CAN2_RX': 'CAN2RX',
           'BOARD_UART_TX': 'Tx', 'BOARD_UART_RX': 'Rx', 'BOARD_I2C_SDA': 'SDAio',
           'BOARD_I2C_SCL': 'SCLio', 'BOARD_BACKLIGHT': 'PWMs', 'BOARD_LCD_DC': 'D/C',
           'BOARD_LCD_MOSI': 'MOSI', 'BOARD_LCD_CLOCK': 'SCLK', 'BOARD_BUZZER': 'PWMb', 'BOARD_BT1': 'BT1'}
checks = [f'_Static_assert({macro}=={mcu[net]},"{macro} differs from EDA {net}");' for macro, net in mapping.items()]
assert pin('U4', 8)['nets'] == ['GND']
assert pin('U4', 11)['nets'] == pin('U6', 7)['nets'] == ['RESETs']
for number in [1, 2, 3]:
    assert pin('U6', number)['nets'] == ['GND']
for number, net in [(3, 'P0'), (2, 'P1'), (1, 'P2')]:
    assert pin('U8', number)['nets'] == [net]
led_bit = int(next(p['name'][1:] for p in pins if p['ref'] == 'U6' and p['nets'] == ['LED1']))
reset_bit = int(next(p['name'][1:] for p in pins if p['ref'] == 'U6' and p['nets'] == ['RESETs']))
expected = {'BOARD_LCD_CS': -1, 'BOARD_LCD_RESET': -1, 'BOARD_STATUS_LED': -1,
            'BOARD_BT2': -1, 'BOARD_BT3': -1, 'BOARD_CAN_STB': -1,
            'BOARD_TCA9534_ADDR': 0x20, 'BOARD_TCA_INPUT_MASK': 7,
            'BOARD_TCA_LED1': led_bit, 'BOARD_TCA_LCD_RESET': reset_bit}
for macro, value in expected.items():
    checks.append(f'_Static_assert({macro}=={value},"{macro}");')
for ref in ['U2', 'U3']:
    assert pin(ref, 7)['nets'] == ['GND']
for port in [1, 2]:
    selected = checks + [f'_Static_assert(BOARD_CAN_TX==BOARD_CAN{port}_TX,"selected TX");',
                         f'_Static_assert(BOARD_CAN_RX==BOARD_CAN{port}_RX,"selected RX");']
    with tempfile.TemporaryDirectory(prefix='wca-pin-check-') as directory:
        source = Path(directory)/'pins.c'
        source.write_text('#include "board_pins.h"\n'+'\n'.join(selected)+'\nint main(void){return 0;}\n')
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        f'-DCONFIG_CAN_LOCAL_PORT={port}', '-I'+str(ROOT/'tests/board_io_stubs'),
                        '-I'+str(ROOT/'firmware/main'), str(source), '-o', str(Path(directory)/'pins')], check=True)
print('PASS: C5 production GPIOs, absent direct pins, expander address/reset/LED and both CAN selections match EDA netlist')
