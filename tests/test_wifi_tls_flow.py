"""Offline fault injection of production TLS flow; no sockets, UART or credentials."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def function(source, marker):
    start = source.index(marker)
    opening = source.index('{', start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == '{') - (source[end] == '}')
        if not depth:
            return source[start:end+1]
    raise AssertionError(marker)


prelude = (ROOT / 'tests/wifi_tls_flow_fixture.c').read_text()
markers = ('static void tls_diagnostic_end(', 'static bool tls_write_count(',
           'static bool tls_write_all(', 'static bool tls_write_batch(',
           'static bool data_socket_options(', 'static void serve_client(')
current = (ROOT / 'firmware/main/network_link.c').read_text()
# Historical comparison is optional: v2 started with a single copied commit.
# Current production fault injection must always run, without a v1 checkout.
old_result = subprocess.run(['git', 'show', '0a1f3c1:firmware/main/network_link.c'],
                            cwd=ROOT, text=True, capture_output=True)
old = old_result.stdout if old_result.returncode == 0 else None
if old is None:
    print('SKIP: v1 historical comparison (0a1f3c1 absent); running current TLS cases')
for source in ([old] if old else []) + [current]:
    serve = function(source, 'static void serve_client(')
    prefix = serve.split('while(network_connected()', 1)[0]
    assert 'collect_batch(' not in prefix and 'xQueueReceive(' not in prefix
if old:
    # The server identity is now pre-parsed. Keep the historical comparison
    # for the rest of session setup, including pin/token authentication.
    def session_setup(source):
        setup = function(source, 'static void serve_client(').split('uint8_t incoming[20]', 1)[0]
        return [line for line in setup.splitlines() if 'esp_tls_cfg_server_t cfg=' not in line]
    assert session_setup(old) == session_setup(current)
cases = ([('old16', old)] if old else []) + [
    ('new16', current), ('new32', current), ('new64', current),
    ('new100hz16', current), ('newcan16', current)]

with tempfile.TemporaryDirectory(prefix='wifi-tls-flow-') as directory:
    path = Path(directory)
    for name, source in cases:
        batch = int(name[-2:])
        tick_ms = 10 if name.startswith('new100hz') else 1
        functions = [function(source, marker) for marker in markers]
        if name != 'old16':
            functions.insert(-1, function(source, 'static void discard_failed_network_queue('))
            functions.insert(-1, function(source, 'static unsigned collect_batch('))
            for marker in ('static alloc_failure_t alloc_failure_read(', 'static void heap_sample_commit(',
                           'static void heap_sample(', 'static void heap_sample_open_window(',
                           'static uint32_t heap_sample_close_window(',
                           'static void heap_monitor_init(',
                           'static void heap_region(', 'static uint32_t heap_alloc_record(',
                           'static bool tls_heap_before(', 'static void tls_heap_after('):
                functions.insert(-1, function(source, marker))
        c = path / (name+'.c')
        c.write_text(prelude.replace('/* PRODUCTION_FUNCTIONS */', '\n'.join(functions)))
        binary = path / name
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-DCAN_WIFI_TCP_NODELAY=0', '-DCAN_WIFI_TLS_BATCH='+str(batch),
                        '-DCAN_TEST_TICK_MS='+str(tick_ms),
                        '-DCAN_TEST_DELIVERY_EPOCH_FENCE='+str(int(name!='old16')),
                        '-DCAN_WIFI_CAN_TCP_NODELAY='+str(int(name == 'newcan16')),
                        '-I'+str(ROOT/'firmware/main'), '-I'+str(ROOT/'tests/stubs'),
                        str(c), str(ROOT/'firmware/main/wifi_uart_diag.c'),
                        '-o', str(binary)], check=True)
        result = subprocess.check_output([str(binary)], text=True, timeout=5)
        print(name+': '+result.strip())
print('PASS: available production TLS flow cases; mock behavior is not hardware proof')
