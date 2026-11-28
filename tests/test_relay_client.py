"""Run tests/relay_client_test.cpp (the DLL relay client) as two processes against
server/relay.py.
Usage: python tests/test_relay_client.py [relay_client_test.exe]
On Linux the executable is built with mingw and run under Wine; on Windows CI pass
the MSVC-built executable. Both processes reach the relay from one machine, so the
relay is told a public address: both players are then presented by that address
and told apart by their DirectPlay ports, as two players behind one router are.
"""
import asyncio
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'server'))
import relay as R  # noqa: E402

PUBLIC = '198.51.100.20'


def build():
    out = pathlib.Path(tempfile.mkdtemp()) / 'relay_client_test.exe'
    subprocess.run(['i686-w64-mingw32-g++-posix', '-std=c++17', '-O1', '-static', '-o', str(out),
                    str(HERE / 'relay_client_test.cpp'), '-lws2_32', '-liphlpapi'], check=True)
    return out


def command(exe):
    if os.name == 'nt':
        return [str(exe)]
    return ['wine', str(exe)]


def main():
    exe = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else build()
    loop = asyncio.new_event_loop()
    ready = threading.Event()
    holder = {}

    def run():
        asyncio.set_event_loop(loop)
        args = type('A', (), dict(bind='127.0.0.1', port=0, http_port=0, public_ip=PUBLIC))
        def started(relay, server):
            holder['relay'], holder['port'] = relay, server.sockets[0].getsockname()[1]
            ready.set()
        try:
            loop.run_until_complete(R.serve(args, started))
        except asyncio.CancelledError:
            pass
    threading.Thread(target=run, daemon=True).start()
    ready.wait(10)
    spec = f"127.0.0.1:{holder['port']}"
    work = pathlib.Path(tempfile.mkdtemp())
    env = dict(os.environ, WINEDEBUG='-all')
    host = subprocess.Popen(command(exe) + ['host', spec], cwd=work, stdout=subprocess.PIPE, text=True, env=env)
    line = host.stdout.readline()
    while line and not line.startswith('READY'):
        print('host:', line.rstrip())
        line = host.stdout.readline()
    assert line.startswith('READY'), 'host did not start'
    joiner = subprocess.run(command(exe) + ['joiner', spec, PUBLIC], cwd=work, capture_output=True, text=True, env=env, timeout=120)
    rest = host.communicate(timeout=60)[0]
    print(''.join('joiner: ' + l + '\n' for l in joiner.stdout.splitlines()), end='')
    print(''.join('host: ' + l + '\n' for l in rest.splitlines()), end='')
    for log in ('host-log', 'joiner-log'):
        path = work / log / 'relay-log.txt'
        if path.exists():
            print(f'--- {log}/relay-log.txt'); print(path.read_text(errors='replace'))
    assert joiner.returncode == 0 and host.returncode == 0, 'relay client test failed'
    assert 'FAIL' not in joiner.stdout + rest
    print('PASS DLL relay client: host/joiner TCP both directions, UDP both ways, addresses virtualised, loopback bypass')
    shutil.rmtree(work, ignore_errors=True)


main()
