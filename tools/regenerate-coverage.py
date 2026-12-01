"""Replay the cartridge and regenerate the exact 0.1.10 discovery input."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import ctypes
import hashlib
import json
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

from gpgx import Core


ROOT = Path(__file__).resolve().parent.parent
EXPECTED_COUNT = 52669
EXPECTED_SHA256 = "d7ca650b8c4e1f14ad37369c0ad2df4e0029c55cf55eb91f485ad93d385274ba"
ROUTES = ("strite-coverage.json", "stage10.json")


def replay(core_path, rom_path, route_path):
    route = json.loads(route_path.read_text())
    buttons = [0] * route["frames"]
    for first, last, ids in route["input"]:
        mask = sum(1 << button for button in set(ids))
        for frame in range(first - 1, last):
            buttons[frame] |= mask

    with TemporaryDirectory(prefix="tf4-reference-") as workdir:
        core = Core(core_path, rom_path, workdir)
        core.want_video = False
        try:
            for mask in buttons:
                core.step(mask)
            core.core.tf4_hits.restype = ctypes.c_void_p
            hits = ctypes.string_at(core.core.tf4_hits(), 0x80000)
        finally:
            core.close()
    return {index * 2 for index, hit in enumerate(hits) if hit}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("core", type=Path, help="Instrumented Genesis Plus GX library")
    parser.add_argument("rom", type=Path, help="Verified US cartridge dump")
    args = parser.parse_args()
    pin = json.loads((ROOT / ".recomp.json").read_text())["original"]["sha1"]
    if hashlib.sha1(args.rom.read_bytes()).hexdigest() != pin:
        parser.error("Unexpected cartridge revision")

    # Isolate both cold boots. Libretro cores keep static state between loads.
    with ProcessPoolExecutor(max_workers=len(ROUTES), mp_context=get_context("spawn")) as pool:
        futures = [
            pool.submit(replay, args.core.resolve(), args.rom.resolve(), ROOT / "routes" / name)
            for name in ROUTES
        ]
        addresses = set().union(*(future.result() for future in futures))

    output = "".join(f"{address:06x}\n" for address in sorted(addresses)).encode("ascii")
    digest = hashlib.sha256(output).hexdigest()
    if len(addresses) != EXPECTED_COUNT or digest != EXPECTED_SHA256:
        parser.error(f"Coverage mismatch: got {len(addresses)} addresses, SHA-256 {digest}")
    (ROOT / "release-addresses.txt").write_bytes(output)
    print(f"Regenerated {len(addresses):,} release addresses, SHA-256 {digest}")


if __name__ == "__main__":
    main()
