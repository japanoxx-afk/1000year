"""End-to-end tests of server/relay.py with simulated player DLLs.
Usage: python tests/test_relay.py
Players connect from different loopback addresses (127.0.0.2, 127.0.0.3) so the
relay sees two distinct player addresses on one machine.
"""
import asyncio
import json
import pathlib
import socket
import struct
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'server'))
import relay as R  # noqa: E402


async def connect(port, source):
    return await asyncio.open_connection('127.0.0.1', port, local_addr=(source, 0))


class Player:
    def __init__(self, port, source):
        self.port, self.source = port, source

    async def start(self, tcp=(), udp=()):
        self.reader, self.writer = await connect(self.port, self.source)
        self.writer.write(R.frame(R.HELLO, R.MAGIC + struct.pack('<H', R.PROTOCOL)))
        kind, body = await R.read_frame(self.reader)
        assert kind == R.WELCOME
        self.id = struct.unpack_from('<I', body)[0]
        self.secret = body[4:20]
        self.seen = R.ip_text(body[20:24])
        await self.ports(tcp, udp)
        return self

    async def ports(self, tcp, udp):
        self.writer.write(R.frame(R.PORTS, struct.pack(f'<H{len(tcp)}H', len(tcp), *tcp) + struct.pack(f'<H{len(udp)}H', len(udp), *udp)))
        await self.writer.drain()
        await asyncio.sleep(0.05)

    async def next(self, timeout=2):
        return await asyncio.wait_for(R.read_frame(self.reader), timeout)

    async def stream(self, kind, payload):
        reader, writer = await connect(self.port, self.source)
        writer.write(R.frame(kind, payload))
        await writer.drain()
        return reader, writer


async def scenario():
    ready = asyncio.get_running_loop().create_future()
    args = type('A', (), dict(bind='127.0.0.1', port=0, http_port=0, public_ip=None))
    task = asyncio.create_task(R.serve(args, lambda relay, server: ready.set_result((relay, server))))
    relay, server = await ready
    port = server.sockets[0].getsockname()[1]
    relay.limits.accept_timeout = 1.0

    a = await Player(port, '127.0.0.2').start(tcp=[2350], udp=[2350])
    b = await Player(port, '127.0.0.3').start(tcp=[47624, 2400], udp=[47624])
    assert (a.seen, b.seen) == ('127.0.0.2', '127.0.0.3')
    print('PASS players register with the address the relay sees')

    # UDP: A -> B's bound port arrives with A's address and ports.
    a.writer.write(R.frame(R.DGRAM, R.ip_bytes('127.0.0.3') + struct.pack('<HH', 47624, 2350) + b'enum'))
    kind, body = await b.next()
    assert kind == R.DGRAM and R.ip_text(body[:4]) == '127.0.0.2' and struct.unpack_from('<HH', body, 4) == (2350, 47624) and body[8:] == b'enum'
    # Unknown address -> NOPEER so the DLL falls back to a direct datagram.
    a.writer.write(R.frame(R.DGRAM, R.ip_bytes('198.51.100.7') + struct.pack('<HH', 47624, 2350) + b'x'))
    kind, body = await a.next()
    assert kind == R.NOPEER and R.ip_text(body[:4]) == '198.51.100.7' and body[4] == 0
    print('PASS datagrams reach the bound port of the addressed player; unknown address answers NOPEER')

    # TCP: A opens to B:47624 (B's DirectPlay listener).
    ra, wa = await a.stream(R.OPEN, struct.pack('<I', a.id) + a.secret + R.ip_bytes('127.0.0.3') + struct.pack('<HH', 47624, 3001))
    kind, body = await b.next()
    assert kind == R.INCOMING
    sid = struct.unpack_from('<I', body)[0]
    assert R.ip_text(body[4:8]) == '127.0.0.2' and struct.unpack_from('<HH', body, 8) == (3001, 47624)
    rb, wb = await b.stream(R.ACCEPT, struct.pack('<I', b.id) + b.secret + struct.pack('<I', sid))
    assert await R.read_frame(ra) == (R.RESULT, b'\1') and await R.read_frame(rb) == (R.RESULT, b'\1')
    wa.write(b'hello host' * 1000)
    await wa.drain()
    got = await asyncio.wait_for(rb.readexactly(10000), 2)
    assert got == b'hello host' * 1000
    wb.write(b'welcome')
    await wb.drain()
    assert await asyncio.wait_for(ra.readexactly(7), 2) == b'welcome'
    status = relay.status()
    assert status['open_streams'] == 1 and status['players'] == 2
    wa.write_eof()
    assert await asyncio.wait_for(rb.read(), 2) == b''          # opener's half-close reaches the host
    wb.close()
    assert await asyncio.wait_for(ra.read(), 2) == b''
    await asyncio.sleep(0.1)
    assert relay.status()['open_streams'] == 0
    print('PASS TCP stream: INCOMING/ACCEPT pairing, both directions, half-close, cleanup')

    # The host connects back to the joiner's listening port.
    rb2, wb2 = await b.stream(R.OPEN, struct.pack('<I', b.id) + b.secret + R.ip_bytes('127.0.0.2') + struct.pack('<HH', 2350, 3002))
    kind, body = await a.next()
    assert kind == R.INCOMING
    ra2, wa2 = await a.stream(R.ACCEPT, struct.pack('<I', a.id) + a.secret + body[:4])
    assert await R.read_frame(rb2) == (R.RESULT, b'\1') and await R.read_frame(ra2) == (R.RESULT, b'\1')
    wb2.write(b'reverse')
    assert await asyncio.wait_for(ra2.readexactly(7), 2) == b'reverse'
    wb2.close(); wa2.close()
    print('PASS reverse connection host -> joiner')

    # Ports nobody reported, unknown addresses and bad credentials are refused.
    r, w = await a.stream(R.OPEN, struct.pack('<I', a.id) + a.secret + R.ip_bytes('127.0.0.3') + struct.pack('<HH', 22, 3003))
    assert await R.read_frame(r) == (R.RESULT, b'\0')
    kind, body = await a.next()
    assert kind == R.NOPEER and body[4] == 1
    r, w = await a.stream(R.OPEN, struct.pack('<I', a.id) + bytes(16) + R.ip_bytes('127.0.0.3') + struct.pack('<HH', 47624, 3004))
    assert await asyncio.wait_for(r.read(), 2) == b''
    r, w = await b.stream(R.ACCEPT, struct.pack('<I', b.id) + b.secret + struct.pack('<I', 999999))
    assert await asyncio.wait_for(r.read(), 2) == b''
    # A target that never accepts: the opener gets RESULT 0 after the timeout.
    r, w = await a.stream(R.OPEN, struct.pack('<I', a.id) + a.secret + R.ip_bytes('127.0.0.3') + struct.pack('<HH', 2400, 3005))
    assert (await b.next())[0] == R.INCOMING
    assert await asyncio.wait_for(R.read_frame(r), 3) == (R.RESULT, b'\0')
    print('PASS unreported ports, wrong secret, unknown stream and unanswered INCOMING are refused')

    # Keep-alive and departure.
    a.writer.write(R.frame(R.PING, b'12345678'))
    assert await a.next() == (R.PONG, b'12345678')
    b.writer.close()
    await asyncio.sleep(0.1)
    assert relay.status()['players'] == 1 and '127.0.0.3' not in relay.by_address
    print('PASS ping/pong and unregister on disconnect')

    # LAN players of the relay host are also reachable at its public address.
    lan = R.Relay(public_ip='203.0.113.9')
    assert lan.aliases_for('192.168.0.20') == ['192.168.0.20', '203.0.113.9']
    assert lan.aliases_for('8.8.8.8') == ['8.8.8.8']
    print('PASS players on the relay host LAN get the public address as alias')

    # Malformed control traffic closes only that connection.
    bad = await Player(port, '127.0.0.4').start()
    bad.writer.write(struct.pack('<I', R.MAX_FRAME + 1))
    assert await asyncio.wait_for(bad.reader.read(), 2) == b''
    assert relay.status()['players'] == 1
    print('PASS oversized frames drop the sender only')

    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


async def health():
    ready = asyncio.get_running_loop().create_future()
    s = socket.socket(); s.bind(('127.0.0.1', 0)); http_port = s.getsockname()[1]; s.close()
    args = type('A', (), dict(bind='127.0.0.1', port=0, http_port=http_port, public_ip=None))
    task = asyncio.create_task(R.serve(args, lambda relay, server: ready.set_result(server)))
    await ready
    reader, writer = await asyncio.open_connection('127.0.0.1', http_port)
    writer.write(b'GET /healthz HTTP/1.1\r\nHost: x\r\n\r\n')
    response = await reader.read()
    assert response.startswith(b'HTTP/1.1 200') and json.loads(response.split(b'\r\n\r\n', 1)[1])['ok'] is True
    print('PASS /healthz')
    task.cancel()


asyncio.run(scenario())
asyncio.run(health())
