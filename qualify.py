"""Compare native end-of-frame WRAM and RGB565 framebuffer hashes to a fixed reference."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('runner', 'rom', 'route', 'reference', 'receipt'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--timeout', type=int, default=300)
    args = parser.parse_args()
    project = Path(__file__).resolve().parent
    pin = json.loads((project/'.recomp.json').read_text())['original']['sha1']
    rom = args.rom.resolve()
    if hashlib.sha1(rom.read_bytes()).hexdigest() != pin:
        parser.error('Unexpected cartridge')
    route = json.loads(args.route.read_text())
    reference = [json.loads(line) for line in args.reference.read_text().splitlines()]
    count = route['frames']
    if [r['frame'] for r in reference] != list(range(1,count+1)):
        parser.error('Reference must cover the entire input route in order')
    # Libretro joypad ids as Genesis Plus GX maps them to a 3-button pad.
    buttons = {0:'B', 1:'A', 8:'C', 3:'START', 4:'UP', 5:'DOWN', 6:'LEFT', 7:'RIGHT'}
    with tempfile.TemporaryDirectory(prefix='tf4-qualify-') as tmp:
        work = Path(tmp)
        # A frame directive sets the held buttons until the next one, so only
        # changes are written (the runner caps a script's directive count).
        script = []
        last = None
        for frame in range(count+1):
            pressed = sorted({b for start,end,ids in route['input']
                              if start <= frame+1 <= end for b in ids})
            if frame == 0 and pressed:
                parser.error('The native startup input must be neutral on this route')
            if frame and pressed != last:
                script.append(f'{frame} '+('+'.join(buttons[b] for b in pressed) or '-'))
                last = pressed
        path = work/'route.input'
        path.write_text('\n'.join(script)+'\n')
        profile = work/'profile'
        profile.mkdir()
        (profile/'settings.ini').write_text(
            '[video]\nwidescreen = 0\nwidescreen_adaptive = 0\n'
        )
        video = work/'video.csv'
        env = dict(os.environ, TF4_RUN_AS_ORIGINAL="1", TF4_VIDEO_HASHES=str(video), TF4_COMPARE_RGB565='1',
                   GENESIS_USER_DIR=str(profile), SDL_RENDER_DRIVER='software',
                   SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
        runner=args.runner.resolve()
        with (work/'runner.log').open('wb') as log:
            subprocess.run([str(runner),str(rom),'--no-launcher',
                            '--input-script',str(path),'--benchmark',str(count+1)],
                           env=env,cwd=work,stdout=log,stderr=log,timeout=args.timeout,check=True)
        with video.open() as stream:
            rows = list(csv.reader(stream))
        if [int(v[0]) for v in rows] != list(range(1,len(rows)+1)) or len(rows)<count:
            raise ValueError('Missing or unordered native video samples')
        failures = {'ram':[], 'video':[]}
        # The runner appends the SHA-256 of work RAM (in the reference core's
        # word-swapped buffer order) to each end-of-frame video record.
        for r,v in zip(reference,rows):
            f=r['frame']
            if len(v)<5:
                raise ValueError(f'Missing native RAM digest at frame {f}')
            if v[4]!=r['ram']:
                failures['ram'].append(f)
            if (int(v[1]),int(v[2]),v[3])!=(r['width'],r['height'],r['video']):
                failures['video'].append(f)
        result=dict(frames=count,rom_sha1=pin,
                    runner_sha256=hashlib.sha256(runner.read_bytes()).hexdigest(),
                    route_sha256=hashlib.sha256(args.route.read_bytes()).hexdigest(),
                    reference_sha256=hashlib.sha256(args.reference.read_bytes()).hexdigest(),
                    failed_frames=failures)
        args.receipt.write_text(json.dumps(result,indent=2)+'\n')
        for kind,frames in failures.items():
            print(kind,count-len(frames),'of',count,'matched',('first difference '+str(frames[0])) if frames else '')
        return int(any(failures.values()))


if __name__=='__main__':
    raise SystemExit(main())
