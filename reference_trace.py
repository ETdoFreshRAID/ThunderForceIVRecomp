"""Run Genesis Plus GX without an audio device and record frame-boundary evidence."""
import argparse
import ctypes as c
import hashlib
import json
from pathlib import Path
import struct
import zlib


class Game(c.Structure):
    _fields_ = [("path", c.c_char_p), ("data", c.c_void_p),
                ("size", c.c_size_t), ("meta", c.c_char_p)]


def png(path, width, height, rgb):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data)))
    stride = width * 3
    rows = b"".join(b"\0" + rgb[i:i+stride] for i in range(0, len(rgb), stride))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
        ">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
        chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "rom", "route", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    rom = args.rom.read_bytes()
    pin = json.loads(Path(__file__).with_name(".recomp.json").read_text())
    if hashlib.sha1(rom).hexdigest() != pin["original"]["sha1"]:
        raise ValueError("Unexpected cartridge revision")
    route = json.loads(args.route.read_text())
    args.output.mkdir(parents=True, exist_ok=False)
    core = c.CDLL(str(args.core.resolve()))
    callbacks = []
    def callback(name, result, *params):
        def register(fn):
            cb = c.CFUNCTYPE(result, *params)(fn)
            callbacks.append(cb)
            getattr(core, "retro_set_" + name)(cb)
            return fn
        return register
    pixel = 0
    frame = 0
    latest = {}
    raw_screen = b""
    directories = str(args.output.resolve()).encode()
    @callback("environment", c.c_bool, c.c_uint, c.c_void_p)
    def environment(command, data):
        nonlocal pixel
        if command in (9, 31):  # system and save directories
            c.cast(data, c.POINTER(c.c_char_p))[0] = directories
            return True
        if command == 10:
            pixel = c.cast(data, c.POINTER(c.c_int))[0]
            return pixel in (0, 1, 2)
        if command == 3:  # may repeat the previous frame
            c.cast(data, c.POINTER(c.c_bool))[0] = True
            return True
        return False
    @callback("video_refresh", None, c.c_void_p, c.c_uint, c.c_uint, c.c_size_t)
    def video(ptr, w, h, pitch):
        nonlocal raw_screen, latest
        if ptr:
            stride = w * (4 if pixel == 1 else 2)
            raw_screen = b"".join(c.string_at(ptr + i*pitch, stride) for i in range(h))
            latest = dict(width=w, height=h, pixel=pixel,
                          video=hashlib.sha256(raw_screen).hexdigest())
    @callback("audio_sample", None, c.c_int16, c.c_int16)
    def audio(left, right):
        pass
    @callback("audio_sample_batch", c.c_size_t, c.c_void_p, c.c_size_t)
    def audio_batch(data, count):
        return count
    @callback("input_poll", None)
    def poll():
        pass
    @callback("input_state", c.c_int16, c.c_uint, c.c_uint, c.c_uint, c.c_uint)
    def input_state(port, device, index, button):
        if port or device != 1 or index:
            return 0
        return int(any(lo <= frame <= hi and button in ids
                       for lo, hi, ids in route["input"]))
    buf = c.create_string_buffer(rom)
    info = Game(str(args.rom.resolve()).encode(), c.cast(buf, c.c_void_p), len(rom), None)
    core.retro_load_game.restype = c.c_bool
    core.retro_get_memory_data.restype = c.c_void_p
    core.retro_get_memory_size.restype = c.c_size_t
    core.retro_init()
    if not core.retro_load_game(c.byref(info)):
        raise RuntimeError("Reference core rejected cartridge")
    manifest = dict(core_sha256=hashlib.sha256(args.core.read_bytes()).hexdigest(),
                    rom_sha1=pin["original"]["sha1"], route=route, frame_origin=1)
    (args.output/"manifest.json").write_text(json.dumps(manifest, indent=2))
    try:
        with (args.output/"frames.jsonl").open("w") as out:
            # Instrumented cores (tools/reference-probe) stamp chip writes by frame.
            set_frame = getattr(core, "tf4_set_frame", None)
            for frame in range(1, route["frames"] + 1):
                if set_frame:
                    set_frame(frame)
                core.retro_run()
                ptr, n = core.retro_get_memory_data(2), core.retro_get_memory_size(2)
                if not ptr or n != 65536 or not latest:
                    raise RuntimeError(f"Missing reference surfaces at {frame}")
                out.write(json.dumps(dict(frame=frame, **latest,
                    ram=hashlib.sha256(c.string_at(ptr, n)).hexdigest())) + "\n")
                if frame in route.get("screens", []):
                    rgb = bytearray()
                    if pixel == 1:
                        for b,g,r,_ in struct.iter_unpack("BBBB",raw_screen):
                            rgb.extend((r,g,b))
                    else:
                        bits = 6 if pixel == 2 else 5
                        mask = (1 << bits) - 1
                        for v, in struct.iter_unpack("<H",raw_screen):
                            rgb.extend((((v >> (5+bits)) & 31)*255//31,
                                        ((v >> 5) & mask)*255//mask, (v&31)*255//31))
                    png(args.output/f"{frame}.png",latest["width"],latest["height"],rgb)
    finally:
        core.retro_unload_game()
        core.retro_deinit()


if __name__ == "__main__":
    main()
