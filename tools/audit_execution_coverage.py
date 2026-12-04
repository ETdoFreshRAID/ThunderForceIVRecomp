"""Compare muted Genesis Plus GX execution traces against emitted 68K instructions."""
import argparse
import ctypes
import hashlib
import json
import random
import re
from pathlib import Path
from gpgx import Core
from audit_handler_tables import targets as handler_tables
from collect_coverage import follows_call

ROOT = Path(__file__).resolve().parents[1]
BUTTONS = (4, 5, 6, 7, 0, 8, 1, 3)
STAGE_STARTS = (1700, 16000, 25000, 42000, 54500, 64500, 77000, 89000, 109000, 150000)


def load_route(path):
    route = json.loads(path.read_bytes())
    masks = [0] * route['frames']
    for start, end, ids in route['input']:
        for i in range(start - 1, min(end, len(masks))):
            masks[i] |= sum(1 << button for button in set(ids))
    return masks


def emitted(directory):
    generated = set()
    invalid = set()
    for f in directory.glob('*_part*.c'):
        source = f.read_bytes()
        boundary = re.compile(rb'tf4_instruction_boundary\(0x([\da-fA-F]+)u')
        generated.update(int(x,16) for x in boundary.findall(source))
        for match in re.finditer(rb'unknown EA|invalid store|NOT IMPLEMENTED|unsupported opcode', source, re.I):
            pos = source.rfind(b'tf4_instruction_boundary(0x', 0, match.start())
            if pos >= 0:
                invalid.add(int(boundary.match(source, pos)[1], 16))
    generated.difference_update(invalid)
    if not generated:
        raise ValueError('Missing generated instruction instrumentation')
    dispatch = {int(x,16) for x in re.findall(rb'\{\s*0x([0-9a-fA-F]+)[uU]?,\s*func_', (directory/'tf4_dispatch.c').read_bytes())}
    if not dispatch:
        raise ValueError('Missing generated dispatch entries')
    return generated, dispatch


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('core', 'rom', 'generated', 'output'):
        p.add_argument(arg, type=Path)
    p.add_argument('--recording', type=Path, action='append', default=[])
    p.add_argument('--baseline-generated', type=Path, help='Report previously missing code by route')
    a = p.parse_args()
    rom = a.rom.read_bytes()
    assert hashlib.sha1(rom).hexdigest() == json.loads((ROOT/'.recomp.json').read_bytes())['original']['sha1']
    generated, dispatch = emitted(a.generated)
    baseline = emitted(a.baseline_generated) if a.baseline_generated else None
    a.output.mkdir(parents=True,exist_ok=True)
    g = None
    maps = []
    def power_on():
        nonlocal g
        if g is not None:
            g.close()
        g = Core(a.core, a.rom, a.output/'system')
        g.want_video = False
        maps.clear()
        for name in ('tf4_hits', 'tf4_targets', 'tf4_returns'):
            fn = getattr(g.core, name)
            fn.restype = ctypes.c_void_p
            maps.append(fn())
    evidence = {}
    newly_observed = {}
    union = [set(),set(),set()]
    initial = None
    def run(name, state, masks, snapshots=None):
        if state is None:
            power_on()
        else:
            g.load(state)
        for ptr in maps:
            ctypes.memset(ptr,0,0x80000)
        for m in masks:
            g.step(m)
            if snapshots is not None and g.frame in STAGE_STARTS:
                snapshots[g.frame] = g.save()
        sets = [{i*2 for i,b in enumerate(ctypes.string_at(ptr,0x80000)) if b} for ptr in maps]
        for accum,s in zip(union,sets):
            accum.update(s)
        if baseline:
            for pc in sets[1] - baseline[1]:
                newly_observed.setdefault(f'{pc:06x}', []).append(name)
        evidence[name] = dict(frames=len(masks),executed=len(sets[0]),targets=len(sets[1]),
                              missing_instructions=sorted(sets[0]-generated),missing_entries=sorted(sets[1]-dispatch))
    base = load_route(ROOT/'routes/stage10.json')
    states = {}
    run('whole-game',initial,base,states)
    candidates = [*ROOT.glob('boot-route.json'), *sorted((ROOT/'routes').glob('stage*.json'))]
    for f in candidates:
        m=load_route(f)
        if m!=base[:len(m)]:
            run(f.stem,initial,m)
        else:
            evidence[f.stem] = dict(prefix_of='whole-game',frames=len(m))
    run('tail-transition',initial,base[:11000]+[0]*2187)
    convert=[sum(1<<b for i,b in enumerate(BUTTONS) if mask>>i&1) for mask in range(256)]
    for path in a.recording:
        lines=path.read_text().splitlines()
        if lines[0].startswith('GENESISREPLAY'):
            masks=[int(line.split()[2],16) for line in lines if line.startswith('I ')]
        else:
            masks=[int(line,16) for line in lines if line.strip()]
        run(path.parent.name+'-'+path.name,initial,[convert[m&255] for m in masks])
    for stage,start in enumerate(STAGE_STARTS,1):
        run(f"stage-{stage}-idle-death", states[start], [0]*5400)
        for seed in range(3):
            rng=random.Random(100*stage+seed)
            masks=[]
            for _ in range(120):
                direction=rng.choice((0,16,32,64,128,80,160))
                masks.extend([direction | (1 if rng.randrange(3) else 0) | rng.choice((0,0,2,256))]*24)
            run(f'stage-{stage}-seed-{seed}',states[start],masks)
    g.close()
    def addresses(values):
        return [f'{pc:06x}' for pc in sorted(values)]
    static = set().union(*handler_tables(rom).values())
    computed_returns = {pc for pc in union[2] if not follows_call(rom, pc)}
    report=dict(static_targets=addresses(static), computed_returns=addresses(computed_returns),
                missing_static_entries=addresses(static-dispatch),
                missing_return_entries=addresses(computed_returns-dispatch),generated=len(generated),dispatch=len(dispatch),executed=addresses(union[0]),
                targets=addresses(union[1]),returns=addresses(union[2]),runs=evidence,
                missing_instructions=addresses(union[0]-generated),missing_entries=addresses(union[1]-dispatch))
    if baseline:
        prior_code, prior_entries = baseline
        tables = handler_tables(rom)
        report['baseline'] = dict(generated=len(prior_code), dispatch=len(prior_entries),
            missing_instructions=addresses(union[0]-prior_code),
            missing_entries=addresses(union[1]-prior_entries),
            missing_returns=addresses(computed_returns-prior_entries),
            missing_static=addresses(static-prior_entries), indirect_uses=newly_observed,
            static_uses={f'{pc:06x}':[key for key, entries in tables.items() if pc in entries]
                         for pc in sorted(static-prior_entries)})
    (a.output/'coverage.json').write_text(json.dumps(report)+'\n')
    print({k:len(v) if isinstance(v,(list,dict)) else v for k,v in report.items()},flush=True)
    return bool(report['missing_instructions'] or report['missing_entries'] or
                report['missing_static_entries'] or report['missing_return_entries'])


if __name__=='__main__':
    raise SystemExit(main())
