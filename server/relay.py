"""DirectPlay connection relay for 천년의신화 (MMyth) players behind routers.

DirectPlay 4 (TCP/IP service provider) connects in both directions: the joiner
connects to the host, and the host connects back to the joiner. A player behind
a router without port forwarding can therefore neither host nor join.

Each player's launcher injects MythReplay.dll, which keeps one control
connection to this relay and redirects DirectPlay's own sockets:

* TCP: DirectPlay connects to a local bridge; the bridge opens a stream
  connection here (OPEN). The relay asks the destination player's DLL (INCOMING)
  to open a stream connection (ACCEPT) and connect to its own local DirectPlay
  port. The two stream connections are then spliced byte for byte.
* UDP: datagrams travel inside the control connection (DGRAM).

Players are addressed by the IP address this server sees (the same address
the HQ net lobby on this host reports as room host IP, and the public IP a
player types for a direct game). Only ports that the destination DLL reported
as DirectPlay listening/bound ports are reachable: the relay cannot be used to
reach anything else.

Standard library only (python:3.12-slim runs this file directly).
"""
import argparse
import asyncio
import ipaddress
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import secrets
import socket
import struct
import time

VERSION = '1.0.0'
PROTOCOL = 1
MAGIC = b'MYRL'
LOG = logging.getLogger('relay')

# Frame: u32 LE length of (type + payload), u8 type, payload.
HELLO, WELCOME, PORTS, DGRAM, NOPEER, INCOMING, OPEN, ACCEPT, RESULT, PING, PONG = range(1, 12)
MAX_FRAME = 16384
MAX_DATAGRAM = 8192
MAX_PORTS = 64


def ip_bytes(text):
    return socket.inet_aton(text)


def ip_text(raw):
    return socket.inet_ntoa(raw)


def frame(kind, payload=b''):
    return struct.pack('<IB', len(payload) + 1, kind) + payload


async def read_frame(reader):
    head = await reader.readexactly(4)
    size = struct.unpack('<I', head)[0]
    if not 1 <= size <= MAX_FRAME:
        raise ValueError(f'bad frame size {size}')
    body = await reader.readexactly(size)
    return body[0], body[1:]


class Limits:
    def __init__(self, max_clients=256, per_ip=16, streams_per_client=64,
                 accept_timeout=10.0, idle_timeout=150.0, udp_per_second=400):
        self.max_clients = max_clients
        self.per_ip = per_ip
        self.streams_per_client = streams_per_client
        self.accept_timeout = accept_timeout
        self.idle_timeout = idle_timeout
        self.udp_per_second = udp_per_second


class Client:
    def __init__(self, cid, ip, aliases, writer):
        self.id = cid
        self.ip = ip
        self.aliases = aliases          # every address other players may use for this player
        self.presented = aliases[-1]    # address shown to other players (public alias for relay-LAN players)
        self.writer = writer
        self.secret = secrets.token_bytes(16)
        self.tcp_ports = set()
        self.udp_ports = set()
        self.streams = 0
        self.udp_window = (0.0, 0)
        self.connected_at = time.time()
        self.bytes_relayed = 0

    def send(self, kind, payload=b''):
        if self.writer.is_closing():
            return False
        # Never let one slow receiver hold unbounded memory.
        if self.writer.transport.get_write_buffer_size() > 1 << 20:
            LOG.warning('client %d (%s) too slow; dropping', self.id, self.ip)
            self.writer.close()
            return False
        self.writer.write(frame(kind, payload))
        return True

    def udp_allowed(self, limit):
        now = time.monotonic()
        start, count = self.udp_window
        if now - start >= 1.0:
            self.udp_window = (now, 1)
            return True
        if count >= limit:
            return False
        self.udp_window = (start, count + 1)
        return True


class Relay:
    def __init__(self, public_ip=None, limits=None):
        self.public_ip = public_ip
        self.limits = limits or Limits()
        self.clients = {}
        self.by_address = {}
        self.pending = {}       # stream id -> (future, opener client, target client)
        self.next_id = 1
        self.started = time.time()
        self.stream_total = 0
        self.datagram_total = 0

    # ----- registry -------------------------------------------------------
    def aliases_for(self, ip):
        aliases = [ip]
        try:
            private = ipaddress.ip_address(ip).is_private
        except ValueError:
            private = False
        # Players on the relay's own LAN appear with a private address, but other
        # players type (or the lobby may report) the public address.
        if private and self.public_ip and self.public_ip not in aliases:
            aliases.append(self.public_ip)
        return aliases

    def register(self, ip, writer):
        if len(self.clients) >= self.limits.max_clients:
            raise ConnectionError('relay full')
        same = sum(1 for c in self.clients.values() if c.ip == ip)
        if same >= self.limits.per_ip:
            raise ConnectionError('too many players from one address')
        cid = self.next_id
        self.next_id += 1
        client = Client(cid, ip, self.aliases_for(ip), writer)
        self.clients[cid] = client
        for address in client.aliases:
            self.by_address.setdefault(address, set()).add(client)
        return client

    def unregister(self, client):
        self.clients.pop(client.id, None)
        for address in client.aliases:
            group = self.by_address.get(address)
            if group:
                group.discard(client)
                if not group:
                    del self.by_address[address]

    def find(self, address, port, kind, sender):
        candidates = list(self.by_address.get(address, ()))
        if not candidates:
            return None
        ports = (lambda c: c.tcp_ports) if kind == 'tcp' else (lambda c: c.udp_ports)
        listening = [c for c in candidates if port in ports(c)]
        if listening:
            # Two players behind one router: prefer the other one.
            others = [c for c in listening if c is not sender]
            return (others or listening)[0]
        if kind == 'udp' and len(candidates) == 1:
            return candidates[0]   # the DLL itself drops ports it does not own
        return None

    def authenticate(self, cid, secret):
        client = self.clients.get(cid)
        if client is None or not secrets.compare_digest(client.secret, secret):
            return None
        return client

    # ----- connections ----------------------------------------------------
    async def handle(self, reader, writer):
        peer = writer.get_extra_info('peername')
        ip = peer[0] if peer else '?'
        try:
            kind, payload = await asyncio.wait_for(read_frame(reader), 15)
            if kind == HELLO:
                await self.control(ip, reader, writer, payload)
            elif kind == OPEN:
                await self.open_stream(ip, reader, writer, payload)
            elif kind == ACCEPT:
                await self.accept_stream(reader, writer, payload)
            else:
                LOG.info('%s: unexpected first frame %d', ip, kind)
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError, ValueError, OSError) as exc:
            LOG.debug('%s: %s', ip, exc)
        finally:
            if not writer.is_closing():
                writer.close()

    async def control(self, ip, reader, writer, payload):
        if payload[:4] != MAGIC or len(payload) < 6:
            raise ValueError('bad hello')
        version = struct.unpack_from('<H', payload, 4)[0]
        if version != PROTOCOL:
            raise ValueError(f'protocol {version}')
        writer.get_extra_info('socket').setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client = self.register(ip, writer)
        LOG.info('player %d connected from %s', client.id, ip)
        client.send(WELCOME, struct.pack('<I', client.id) + client.secret + ip_bytes(client.presented))
        try:
            while True:
                kind, body = await asyncio.wait_for(read_frame(reader), self.limits.idle_timeout)
                if kind == PING:
                    client.send(PONG, body[:16])
                elif kind == PORTS:
                    self.update_ports(client, body)
                elif kind == DGRAM:
                    self.datagram(client, body)
                else:
                    raise ValueError(f'unexpected control frame {kind}')
        finally:
            self.unregister(client)
            LOG.info('player %d (%s) left', client.id, ip)

    def update_ports(self, client, body):
        count = struct.unpack_from('<H', body, 0)[0]
        if count > MAX_PORTS:
            raise ValueError('too many ports')
        tcp = struct.unpack_from(f'<{count}H', body, 2)
        offset = 2 + 2 * count
        udp_count = struct.unpack_from('<H', body, offset)[0]
        if udp_count > MAX_PORTS:
            raise ValueError('too many ports')
        udp = struct.unpack_from(f'<{udp_count}H', body, offset + 2)
        client.tcp_ports = {p for p in tcp if p}
        client.udp_ports = {p for p in udp if p}
        LOG.info('player %d ports tcp=%s udp=%s', client.id, sorted(client.tcp_ports), sorted(client.udp_ports))

    def datagram(self, client, body):
        if len(body) < 8 or len(body) - 8 > MAX_DATAGRAM:
            raise ValueError('bad datagram')
        dst = ip_text(body[:4])
        dst_port, src_port = struct.unpack_from('<HH', body, 4)
        if not client.udp_allowed(self.limits.udp_per_second):
            return
        target = self.find(dst, dst_port, 'udp', client)
        if target is None:
            client.send(NOPEER, body[:4] + b'\0')
            return
        self.datagram_total += 1
        target.send(DGRAM, ip_bytes(client.presented) + struct.pack('<HH', src_port, dst_port) + body[8:])

    async def open_stream(self, ip, reader, writer, payload):
        if len(payload) != 4 + 16 + 4 + 2 + 2:
            raise ValueError('bad open')
        cid = struct.unpack_from('<I', payload)[0]
        opener = self.authenticate(cid, payload[4:20])
        if opener is None:
            raise ConnectionError('unknown player')
        dst = ip_text(payload[20:24])
        dst_port, src_port = struct.unpack_from('<HH', payload, 24)
        target = self.find(dst, dst_port, 'tcp', opener)
        if target is None or opener.streams >= self.limits.streams_per_client:
            writer.write(frame(RESULT, b'\0'))
            await writer.drain()
            if target is None:
                opener.send(NOPEER, payload[20:24] + b'\1')
            return
        sid = self.next_id
        self.next_id += 1
        future = asyncio.get_running_loop().create_future()
        self.pending[sid] = (future, opener, target)
        target.send(INCOMING, struct.pack('<I', sid) + ip_bytes(opener.presented) + struct.pack('<HH', src_port, dst_port))
        try:
            other_reader, other_writer, finished = await asyncio.wait_for(future, self.limits.accept_timeout)
        except asyncio.TimeoutError:
            writer.write(frame(RESULT, b'\0'))
            await writer.drain()
            LOG.info('stream %d to %s:%d not accepted', sid, dst, dst_port)
            return
        finally:
            self.pending.pop(sid, None)
        opener.streams += 1
        target.streams += 1
        self.stream_total += 1
        LOG.info('stream %d: %s:%d -> %s:%d', sid, opener.ip, src_port, target.ip, dst_port)
        try:
            for w in (writer, other_writer):
                w.get_extra_info('socket').setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                w.write(frame(RESULT, b'\1'))
            await asyncio.gather(self.pipe(reader, other_writer, opener), self.pipe(other_reader, writer, target))
        finally:
            opener.streams -= 1
            target.streams -= 1
            other_writer.close()
            finished.set()
            LOG.info('stream %d closed', sid)

    async def accept_stream(self, reader, writer, payload):
        if len(payload) != 4 + 16 + 4:
            raise ValueError('bad accept')
        cid = struct.unpack_from('<I', payload)[0]
        client = self.authenticate(cid, payload[4:20])
        sid = struct.unpack_from('<I', payload, 20)[0]
        entry = self.pending.get(sid)
        if client is None or entry is None or entry[2] is not client or entry[0].done():
            raise ConnectionError('unknown stream')
        finished = asyncio.Event()
        entry[0].set_result((reader, writer, finished))
        # The opener's task splices both connections; keep this one open until it ends.
        await finished.wait()

    async def pipe(self, reader, writer, owner):
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                owner.bytes_relayed += len(data)
                writer.write(data)
                await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            if not writer.is_closing():
                try:
                    writer.write_eof()
                except (OSError, RuntimeError):
                    writer.close()

    def status(self):
        return {
            'ok': True,
            'version': VERSION,
            'uptime': int(time.time() - self.started),
            'players': len(self.clients),
            'open_streams': sum(c.streams for c in self.clients.values()) // 2,
            'streams_total': self.stream_total,
            'datagrams_total': self.datagram_total,
        }


async def http_status(relay, reader, writer):
    try:
        line = await asyncio.wait_for(reader.readline(), 5)
        while (await asyncio.wait_for(reader.readline(), 5)) not in (b'\r\n', b'\n', b''):
            pass
        path = line.split()[1].decode() if len(line.split()) > 1 else '/'
        body = json.dumps(relay.status()).encode() if path in ('/', '/healthz') else b'{"ok":false}'
        code = '200 OK' if path in ('/', '/healthz') else '404 Not Found'
        writer.write(f'HTTP/1.1 {code}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode() + body)
        await writer.drain()
    except (asyncio.TimeoutError, OSError, IndexError):
        pass
    finally:
        writer.close()


async def serve(args, ready=None):
    relay = Relay(public_ip=args.public_ip)
    server = await asyncio.start_server(relay.handle, args.bind, args.port)
    servers = [server]
    if args.http_port:
        servers.append(await asyncio.start_server(lambda r, w: http_status(relay, r, w), args.bind, args.http_port))
    LOG.info('relay %s listening on %s:%d (public %s)', VERSION, args.bind, args.port, args.public_ip or '-')
    if ready:
        ready(relay, server)
    async with server:
        await asyncio.gather(*(s.serve_forever() for s in servers))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--bind', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=30614)
    parser.add_argument('--http-port', type=int, default=30615)
    parser.add_argument('--public-ip', default=os.environ.get('RELAY_PUBLIC_IP') or None,
                        help='public address of this host, used for players on its own LAN')
    parser.add_argument('--data', default=None, help='folder for relay.log')
    args = parser.parse_args(argv)
    handlers = [logging.StreamHandler()]
    if args.data:
        os.makedirs(args.data, exist_ok=True)
        handlers.append(RotatingFileHandler(os.path.join(args.data, 'relay.log'), maxBytes=1 << 20, backupCount=3, encoding='utf-8'))
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s', handlers=handlers)
    try:
        asyncio.run(serve(args))
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
