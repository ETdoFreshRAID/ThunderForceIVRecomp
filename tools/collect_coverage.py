"""Merge reference-core execution coverage for a route into discovery inputs.

Replays ROUTE on Genesis Plus GX built with tools/reference-probe/sound-dump.patch
(muted), then unions the executed instruction starts into
evidence/executed-pcs.txt (game.toml runtime_exec_file) and the observed
JSR/JMP (ea) destinations into [functions] extra in game.toml. Only
addresses inside the cartridge ROM are kept. Generated C is never edited:
rebuild after running this so CMake regenerates it.
"""
import argparse
import ctypes as c
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gpgx import Core, route_buttons  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EXEC = ROOT / 'evidence' / 'executed-pcs.txt'
TOML = ROOT / 'game.toml'


def read_set(path):
    return {int(x, 16) for x in path.read_text().split()} if path.exists() else set()


def follows_call(rom, t):
    w = lambda x: rom[x] << 8 | rom[x + 1] if 0 <= x < len(rom) - 1 else -1
    return ((w(t - 2) & 0xFF00) == 0x6100 and w(t - 2) & 0xFF not in (0, 0xFF)) or \
       w(t - 4) == 0x6100 or (0x4E90 <= w(t - 2) <= 0x4E97) or \
       (0x4EA8 <= w(t - 4) <= 0x4EBB) or (0x4EB0 <= w(t - 4) <= 0x4EB7) or w(t - 6) == 0x4EB9


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('core')
    p.add_argument('rom')
    p.add_argument('route')
    p.add_argument('--workdir', default='coverage-system')
    a = p.parse_args()
    route = json.loads(Path(a.route).read_text())
    core = Core(a.core, a.rom, a.workdir)
    core.want_video = False
    for f in range(1, route['frames'] + 1):
        core.step(route_buttons(route, f))
    core.core.tf4_hits.restype = c.c_void_p
    core.core.tf4_targets.restype = c.c_void_p
    core.core.tf4_returns.restype = c.c_void_p
    hits = c.string_at(core.core.tf4_hits(), 0x80000)
    targets = c.string_at(core.core.tf4_targets(), 0x80000)
    executed = {i * 2 for i, b in enumerate(hits) if b}
    jumped = {i * 2 for i, b in enumerate(targets) if b}
    # RTS/RTR destinations that do not follow a JSR/BSR are computed returns
    # (a routine rewrote its return address); they need their own entries.
    rom = Path(a.rom).read_bytes()
    returns = c.string_at(core.core.tf4_returns(), 0x80000)
    jumped |= {i * 2 for i, b in enumerate(returns) if b and not follows_call(rom, i * 2)}
    core.close()

    old = read_set(EXEC)
    merged = old | executed
    EXEC.write_text(''.join(f'{x:06x}\n' for x in sorted(merged)))

    text = TOML.read_text()
    m = re.search(r'^extra = \[(.*?)\]', text, re.M | re.S)
    extra = {int(x, 16) for x in re.findall(r'0x[0-9a-fA-F]+', m.group(1))}
    new_extra = extra | jumped
    body = ', '.join(f'0x{x:06x}' for x in sorted(new_extra))
    text = text[:m.start()] + f'extra = [{body}]' + text[m.end():]
    text = re.sub(r'^runtime_exec_file = .*$', 'runtime_exec_file = "evidence/executed-pcs.txt"', text, flags=re.M)
    TOML.write_text(text)
    print(json.dumps(dict(route_frames=route['frames'], executed=len(executed),
                          executed_total=len(merged), new_executed=len(merged - old),
                          transfer_targets=len(jumped), extra_total=len(new_extra),
                          new_extra=sorted(f'{x:06x}' for x in new_extra - extra))))


if __name__ == '__main__':
    main()
