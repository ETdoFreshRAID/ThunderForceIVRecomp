"""Decode bounded inline tables at known object and boss dispatch sites."""
from pathlib import Path
import json
import re
import sys


def targets(rom):
    # (table address, entry size, base added by the dispatcher).
    tables = [(addr, 4, 0) for addr in (
        0x4174e, 0x484e8, 0x485cc, 0x5a48a, 0x5ac84, 0x5ad74,
        0x5ae64, 0x60170, 0x5f04c, 0x3b500)]
    tables += [(addr, 2, 0x30000) for addr in (0x343b2, 0x35c7c, 0x3653e, 0x36d62)]
    tables += [(addr, 2, 0x3cd34) for addr in (
        0x3cefa, 0x3cf20, 0x3d0e0, 0x3d1b8, 0x3d470, 0x3d5fa)]
    # The object loop at $324CE indexes the 640-entry absolute-handler
    # array. Its first entry follows RTS and its last immediately precedes
    # the shared no-op handler at $32F18.
    tables.append((0x32518, 4, 0))
    for dispatcher, size, base in ((0x33a9a, 2, 0x30000), (0x33ab0, 4, 0)):
        jump = bytes.fromhex('4ef9') + dispatcher.to_bytes(4, 'big')
        for match in re.finditer(re.escape(jump), rom):
            pc = match.start()
            if pc & 1:
                continue
            if rom[pc-4:pc-2] == bytes.fromhex('41fa'):
                table = pc - 2 + int.from_bytes(rom[pc-2:pc], 'big', signed=True)
            elif rom[pc-6:pc-4] == bytes.fromhex('207c'):
                table = int.from_bytes(rom[pc-4:pc], 'big')
            else:
                raise ValueError(f'Unrecognized dispatcher argument at {pc:06x}')
            tables.append((table, size, base))
    result = {}
    for table, size, base in tables:
        pos = table
        end = {0x5f04c: 0x5f090, 0x3b500: 0x3b508, 0x32518: 0x32f18, 0x530ac: 0x530c0,
               0x543be: 0x543d6, 0x54804: 0x54814, 0x54afc: 0x54b18,
               0x54da8: 0x54dc8, 0x55274: 0x552c4, 0x5a264: 0x5a270}.get(table, len(rom))
        entries = []
        while pos < end:
            value = int.from_bytes(rom[pos:pos+size], 'big', signed=base == 0x3cd34)
            entry = base + value
            if entry % 2 or not 0x200 <= entry < len(rom) or len(entries) >= (640 if table == 0x32518 else 128):
                raise ValueError(f'Invalid table boundary at {table:06x}')
            if entry > table:
                end = min(end, entry)
            entries.append(entry)
            pos += size
        if pos != end:
            raise ValueError(f'Table overlaps first handler at {table:06x}')
        result[f'{table:06x}'] = entries
    return result


if __name__ == '__main__':
    print(json.dumps(targets(Path(sys.argv[1]).read_bytes())))
