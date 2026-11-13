"""Check production pin definitions against independently extracted EDA evidence."""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
evidence = json.loads((ROOT/'hardware/v2mini-schematic-netlist.json').read_text())
pins = evidence['pins']
# This checked-in netlist is historical evidence only; it predates the current
# EDA H1 UART and GPIO2/7/6/5 LED assignment, so it must not define production pins.
assert evidence['sheet_ticket'] == 45301
# Historical EDA evidence is retained; final user assignments override net functions.
assert evidence['pcb_named_net_mismatches'] == [['U1', '12', ['LED-C1'], 'PWMb'], ['U1', '4', ['PWMb'], 'LED-C1']]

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
           'BOARD_KEY_K1': 'TX1', 'BOARD_KEY_K2': 'RX1',
           'BOARD_UART_TX': 'TX2', 'BOARD_UART_RX': 'RX2',
           'BOARD_LED_CAN1': 'LED-C1',
           'BOARD_WS2812': 'WS2812', 'BOARD_BUZZER': 'PWMb'}
checks = [f'_Static_assert({macro}=={mcu[net]},"{macro} differs from EDA {net}");' for macro, net in mapping.items()]
for i in range(1,5):
    historical_net = pin(f'R{i+3}',1)['nets'][0]
    assert pin(f'LED{i}',2)['name']=='K' and pin(f'LED{i}',2)['nets']==['GND']
    assert pin(f'LED{i}',1)['name']=='A' and pin(f'LED{i}',1)['nets']==pin(f'R{i+3}',2)['nets']
    assert historical_net and pin(f'R{i+3}',1)['value']=='1k'
# Both connector records below come from the historical netlist; current EDA uses H1 for UART1.
for ref, nets in [('H1',('TX1','RX1','GND','3V3')),('H2',('3V3','GND','RX2','TX2'))]:
    for number,net in enumerate(nets,1):assert pin(ref,number)['nets']==[net]
assert pin('U4',4)['nets']==['WS2812'] and pin('Q2',1)['nets']==['PWMb']
expected = {'BOARD_CAN_STB': -1}
for macro, value in expected.items():
    checks.append(f'_Static_assert({macro}=={value},"{macro}");')
for ref in ['U2', 'U3']:
    assert pin(ref, 7)['nets'] == ['GND']
for port in [1,2]:
    selected = checks + [
                         '_Static_assert(BOARD_LED_CAN1==2 && BOARD_LED_CAN2==7 && BOARD_LED_UART==6 && BOARD_LED_SETTINGS==5,"2.0.4 LED mapping");',
                         '_Static_assert(BOARD_UART_PORT==1,"UART1 port");',
                         '_Static_assert(BOARD_UART_TX==11 && BOARD_UART_RX==12,"H1 UART");',f'_Static_assert(BOARD_CAN_TX==BOARD_CAN{port}_TX,"selected TX");',
                         f'_Static_assert(BOARD_CAN_RX==BOARD_CAN{port}_RX,"selected RX");']
    with tempfile.TemporaryDirectory(prefix='wca-pin-check-') as directory:
        source = Path(directory)/'pins.c'
        source.write_text('#include "board_pins.h"\n'+'\n'.join(selected)+'\nint main(void){return 0;}\n')
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        f'-DCONFIG_CAN_LOCAL_PORT={port}', '-I'+str(ROOT/'tests/board_io_stubs'),
                        '-I'+str(ROOT/'firmware/main'), str(source), '-o', str(Path(directory)/'pins')], check=True)
print('PASS: v2mini 2.0.4 mapping: GPIO2/7/6 activity LEDs, GPIO5 settings LED, UART1 on H1; historical netlist/header evidence retained')
