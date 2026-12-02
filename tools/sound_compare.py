"""Compare native FM/PSG chip writes with an instrumented Genesis Plus GX dump.

The reference dump comes from reference_trace.py with TF4_SND_DUMP set on a
core built with tools/reference-probe/sound-dump.patch. Each line is
"<frame> <master-cycle> FM<port>|PSG <hex>" (other event lines are ignored).
The native side uses the runner's GENESIS_AUDIO_WRITEDUMP stream for the same
scripted route.

Writes are compared as decoded register events: FM address/data pairs become
(bank, register, value) and PSG bytes stay raw. The reference may be a raw
dump or a per-frame hash file made with --write-hashes; the hash file holds
only SHA-256 digests, so it can be committed without the music data. Both
modes check every frame's ordered FM and PSG register writes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

# Libretro joypad ids as Genesis Plus GX maps them to a 3-button pad.
BUTTONS = {0: 'B', 1: 'A', 8: 'C', 3: 'START', 4: 'UP', 5: 'DOWN', 6: 'LEFT', 7: 'RIGHT'}
NATIVE_RE = re.compile(r'f=\d+ sl=\d+ (FM  p(\d)|PSG) \$([0-9A-F]{2}) mc=(\d+) wf=(\d+)')


def decode(raw):
    """raw: iterable of (frame, cycle, kind, port, value) in issue order."""
    # The YM2612 has one address latch with a bank bit: a data write to
    # either data port goes to the last address written (bank included).
    latch = (0, 0)
    fm, psg = [], []
    for frame, cycle, kind, port, value in raw:
        if kind == 'PSG':
            psg.append((frame, cycle, value))
        elif port in (0, 2):
            latch = (port >> 1, value)
        else:
            fm.append((frame, cycle, (latch[0], latch[1], value)))
    return fm, psg


def load_reference(path):
    raw = []
    for line in Path(path).read_text().splitlines():
        frame, cycle, kind, value = line.split()
        if kind != 'PSG' and not (kind.startswith('FM') and kind[2:].isdigit()):
            continue
        port = 0 if kind == 'PSG' else int(kind[2:])
        raw.append((int(frame), int(cycle), 'PSG' if kind == 'PSG' else 'FM', port, int(value, 16)))
    return decode(raw)


def load_native(path, frame_offset):
    raw = []
    for line in Path(path).read_text().splitlines():
        m = NATIVE_RE.match(line)
        if not m:
            continue
        kind = 'PSG' if m.group(1) == 'PSG' else 'FM'
        raw.append((int(m.group(5)) + frame_offset, int(m.group(4)), kind,
                    int(m.group(2) or 0), int(m.group(3), 16)))
    return decode(raw)


def frame_hashes(fm, psg, frames):
    """Per-frame SHA-256 of the ordered register writes (values only)."""
    rows = {f: ([], []) for f in range(1, frames + 1)}
    for frame, _, event in fm:
        if frame in rows:
            rows[frame][0].append('%d:%02X=%02X' % event)
    for frame, _, value in psg:
        if frame in rows:
            rows[frame][1].append('%02X' % value)
    digest = lambda items: hashlib.sha256(' '.join(items).encode()).hexdigest()
    return [dict(frame=f, fm=digest(a), fm_writes=len(a), psg=digest(b), psg_writes=len(b))
            for f, (a, b) in rows.items()]


def compare_hashes(reference, native):
    out = {}
    for kind in ('fm', 'psg'):
        bad = [r['frame'] for r, n in zip(reference, native)
               if (r[kind], r[kind + '_writes']) != (n[kind], n[kind + '_writes'])]
        out[kind] = dict(reference=sum(r[kind + '_writes'] for r in reference),
                         native=sum(n[kind + '_writes'] for n in native),
                         failed_frames=bad, first_difference=bad[0] if bad else None,
                         match=not bad and len(reference) == len(native))
    return out


def run_native(runner, rom, route, frames, work, timeout=3600):
    script, last = [], None   # only changes: a directive holds until the next
    for frame in range(1, frames + 1):
        pressed = sorted({b for lo, hi, ids in route['input'] if lo <= frame + 1 <= hi for b in ids})
        if pressed != last:
            script.append(f'{frame} ' + ('+'.join(BUTTONS[b] for b in pressed) or '-'))
            last = pressed
    (work / 'route.input').write_text('\n'.join(script) + '\n')
    dump = work / 'native.snd'
    env = dict(os.environ, GENESIS_USER_DIR=str(work), SDL_VIDEODRIVER='dummy', TF4_RUN_AS_ORIGINAL='1', GENESIS_AUDIO_WRITEDUMP=str(dump),
               SDL_RENDER_DRIVER='software', SDL_AUDIODRIVER='dummy')
    with (work / 'runner.log').open('wb') as log:
        subprocess.run([str(runner), str(rom), '--turbo', '--no-launcher', '--input-script',
                        str(work / 'route.input'), '--max-frames', str(frames + 1)],
                       env=env, cwd=work, stdout=log, stderr=log, timeout=timeout, check=True)
    return dump


def first_diff(ref, nat, key):
    for i, (r, n) in enumerate(zip(ref, nat)):
        if key(r) != key(n):
            return i
    return None if len(ref) == len(nat) else min(len(ref), len(nat))


def report(name, ref, nat, limit):
    out = dict(reference=len(ref), native=len(nat))
    value = first_diff(ref, nat, lambda e: e[2])
    frame = first_diff(ref, nat, lambda e: (e[0], e[2]))
    out['first_value_difference'] = value
    out['first_frame_difference'] = frame
    for label, idx in (('value', value), ('frame', frame)):
        if idx is not None:
            out[label + '_context'] = dict(
                reference=[list(e[:2]) + [list(e[2]) if isinstance(e[2], tuple) else e[2]] for e in ref[max(0, idx - 2):idx + 3]],
                native=[list(e[:2]) + [list(e[2]) if isinstance(e[2], tuple) else e[2]] for e in nat[max(0, idx - 2):idx + 3]])
    if limit is not None:
        out['frames'] = limit
    out['match'] = value is None and frame is None
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('runner', type=Path)
    p.add_argument('rom', type=Path)
    p.add_argument('route', type=Path)
    p.add_argument('reference', type=Path, help='raw reference dump or per-frame hash .jsonl')
    p.add_argument('--native-dump', type=Path, help='reuse an existing native dump')
    p.add_argument('--frame-offset', type=int, default=1,
                   help='added to native wall frames (the runner counts from 0)')
    p.add_argument('--write-hashes', type=Path, help='write per-frame hashes of a raw reference dump')
    p.add_argument('--receipt', type=Path)
    p.add_argument('--timeout', type=int, default=3600, help='seconds allowed for the native run')
    args = p.parse_args()
    route = json.loads(args.route.read_text())
    frames = route['frames']
    rom = args.rom.resolve()
    pin = json.loads((Path(__file__).resolve().parent.parent / '.recomp.json').read_text())['original']['sha1']
    if hashlib.sha1(rom.read_bytes()).hexdigest() != pin:
        p.error('Unexpected cartridge')
    hashed = args.reference.suffix == '.jsonl'
    if not hashed:
        rfm, rpsg = load_reference(args.reference)
        if args.write_hashes:
            args.write_hashes.write_text(''.join(json.dumps(r) + '\n' for r in frame_hashes(rfm, rpsg, frames)))
            return 0
    with tempfile.TemporaryDirectory(prefix='tf4-sound-') as tmp:
        dump = args.native_dump or run_native(args.runner.resolve(), rom, route, frames, Path(tmp), args.timeout)
        nfm, npsg = load_native(dump, args.frame_offset)
    clip = lambda seq: [e for e in seq if e[0] <= frames]
    result = dict(frames=frames, rom_sha1=pin,
                  runner_sha256=hashlib.sha256(args.runner.read_bytes()).hexdigest(),
                  route_sha256=hashlib.sha256(args.route.read_bytes()).hexdigest(),
                  reference_sha256=hashlib.sha256(args.reference.read_bytes()).hexdigest())
    if hashed:
        reference = [json.loads(line) for line in args.reference.read_text().splitlines()]
        if [r['frame'] for r in reference] != list(range(1, frames + 1)):
            p.error('Reference hashes must cover the entire route in order')
        result.update(compare_hashes(reference, frame_hashes(nfm, npsg, frames)))
    else:
        result.update(fm=report('fm', clip(rfm), clip(nfm), frames),
                      psg=report('psg', clip(rpsg), clip(npsg), frames))
    text = json.dumps(result, indent=1)
    if args.receipt:
        args.receipt.write_text(text + '\n')
    for kind in ('fm', 'psg'):
        r = result[kind]
        first = r.get('first_difference', r.get('first_value_difference'))
        print(kind, r['native'], 'of', r['reference'], 'writes;',
              'all frames matched' if r['match'] else f'first difference {first}')
    return int(not (result['fm']['match'] and result['psg']['match']))


if __name__ == '__main__':
    raise SystemExit(main())
