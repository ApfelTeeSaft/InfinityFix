import struct, zlib, hashlib, io, zipfile
from functools import lru_cache
KEY = bytes.fromhex('681BBEEA63160188F9B7945104A51499')


def mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = (a << 1 ^ (0x11b if a & 128 else 0)) & 255
        b >>= 1
    return r


def power(a, n):
    r = 1
    while n:
        if n & 1:
            r = mul(r, a)
        a = mul(a, a)
        n >>= 1
    return r


def rot(x, i):
    return (x << i | x >> 8 - i) & 255


S = tuple(((lambda a: a ^ rot(a, 1) ^ rot(a, 2) ^ rot(a, 3) ^ rot(a, 4) ^ 0x63)(power(i, 254) if i else 0) for i in range(256)))
M2 = tuple((mul(i, 2) for i in range(256)))
M3 = tuple((M2[i] ^ i for i in range(256)))


def schedule(key):
    w = list(key)
    r = 1
    while len(w) < 176:
        t = w[-4:]
        if len(w) % 16 == 0:
            t = [S[t[1]] ^ r, S[t[2]], S[t[3]], S[t[0]]]
            r = M2[r]
        for x in t:
            w.append(w[-16] ^ x)
    return tuple((tuple(w[i:i + 16]) for i in range(0, 176, 16)))


R = schedule(KEY)


def aes(block):
    s = [x ^ y for x, y in zip(block, R[0])]
    for n in range(1, 11):
        s = [S[s[i]] for i in (0, 5, 10, 15, 4, 9, 14, 3, 8, 13, 2, 7, 12, 1, 6, 11)]
        if n != 10:
            for i in range(0, 16, 4):
                a, b, c, d = s[i:i + 4]
                s[i:i + 4] = [
                    M2[a] ^ M3[b] ^ c ^ d, a ^ M2[b] ^ M3[c] ^ d, a ^ b ^ M2[c] ^ M3[d], M3[a] ^ b ^ c ^ M2[d]
                ]
        s = [a ^ b for a, b in zip(s, R[n])]
    return bytes(s)


@lru_cache(maxsize=32768)
def streamblock(i):
    return aes(i.to_bytes(16, 'big'))


def crypt(data, offset=0):
    start = offset // 16
    skip = offset % 16
    key = b''.join((streamblock(i) for i in range(start, (offset + len(data) + 15) // 16)))[skip:skip + len(data)]
    return bytes((a ^ b for a, b in zip(data, key)))


class Archive:

    def __init__(self, raw):
        self.raw = raw
        head = crypt(raw[:8])
        assert head[:4] == b'PK\xff\xff', 'Not DI3 archive'
        n = struct.unpack_from('<I', head, 4)[0]
        assert 0 < n <= 100000 and 8 + 8 * n < len(raw)
        self.table = list(struct.iter_unpack('<II', crypt(raw[:8 + 8 * n])[8:]))
        self.end = crypt(raw[-22:])
        assert self.end[:4] == b'PK\x05\x06'
        _, _, disk, nd, nall, cs, co, comment = struct.unpack('<4s4H2IH', self.end)
        assert disk == 0 and nd == nall == n and (comment == 0) and (co + cs == len(raw) - 22)
        self.central = crypt(raw[co:co + cs], 22)
        self.entries = {}
        self.physical = []
        self.lookup = {}
        self.central_entries = []
        pos = 0
        for _ in range(n):
            h = self.central[pos:pos + 46]
            assert h[:4] == b'PK\x01\x02'
            nl, el, cl = struct.unpack_from('<3H', h, 28)
            end = pos + 46 + nl + el + cl
            name = self.central[pos + 46:pos + 46 + nl].decode('utf-8')
            off = struct.unpack_from('<I', h, 42)[0]
            self.central_entries.append((name, off, self.central[pos:end]))
            pos = end
        assert pos == len(self.central)
        order = sorted(self.table, key=lambda x: x[1])
        assert order[0][1] == 8 + n * 8
        for i, (lookup, off) in enumerate(order):
            h = crypt(raw[off:off + 30])
            sig, v, flags, method, t, d, crc, c, u, nl, el = struct.unpack('<4s5H3I2H', h)
            assert sig == b'PK\x03\x04' and (not flags & 9) and (method in (0, 8, 12, 14))
            hs = 30 + nl + el
            hdr = crypt(raw[off:off + hs])
            name = hdr[30:30 + nl].decode('utf-8')
            assert name not in self.entries
            enc = min(512, c)
            compressed = crypt(raw[off:off + hs + enc])[hs:] + raw[off + hs + enc:off + hs + c]
            end = order[i + 1][1] if i + 1 < n else co
            assert off + hs + c <= end
            data = zipfile._get_decompressor(method).decompress(compressed) if method else compressed
            assert len(data) == u and zlib.crc32(data) == crc, (name, 'CRC')
            self.entries[name] = data
            self.physical.append((name, off, hdr, method, raw[off:off + hs + c], raw[off + hs + c:end]))
            self.lookup[off] = name
        assert {x[0] for x in self.central_entries} == set(self.entries)

    def namelist(self):
        return list(self.entries)

    def read(self, name):
        return self.entries[name]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def replace(self, replacements):
        assert set(replacements) <= set(self.entries)
        output = bytearray(b'\0' * (8 + 8 * len(self.table)))
        offsets = {}
        meta = {}
        for name, old, hdr, method, raw, gap in self.physical:
            offsets[old] = len(output)
            if name not in replacements:
                output.extend(raw)
            else:
                data = replacements[name]
                c = zlib.compressobj(6, zlib.DEFLATED, -15)
                packed = c.compress(data) + c.flush()
                h = bytearray(hdr)
                struct.pack_into('<H', h, 8, 8)
                struct.pack_into('<III', h, 14, zlib.crc32(data), len(packed), len(data))
                meta[name] = (zlib.crc32(data), len(packed), len(data))
                n = min(512, len(packed))
                output.extend(crypt(bytes(h) + packed[:n]) + packed[n:])
            output.extend(gap)
        central = bytearray()
        for name, old, raw in self.central_entries:
            h = bytearray(raw)
            struct.pack_into('<I', h, 42, offsets[old])
            if name in meta:
                struct.pack_into('<H', h, 10, 8)
                struct.pack_into('<III', h, 16, *meta[name])
            central.extend(h)
        co = len(output)
        output.extend(crypt(central, 22))
        end = bytearray(self.end)
        struct.pack_into('<II', end, 12, len(central), co)
        output.extend(crypt(end))
        header = b'PK\xff\xff' + struct.pack('<I', len(self.table)) + b''.join((
            struct.pack('<II', h, offsets[o]) for h, o in self.table
        ))
        output[:len(header)] = crypt(header)
        result = bytes(output)
        checked = Archive(result)
        assert checked.entries == dict(self.entries, **replacements)
        assert [h for h, o in checked.table] == [h for h, o in self.table]
        return result
