"""Minimal ctypes driver for a Genesis Plus GX libretro core (muted).

Shared by the route tools. Audio is discarded, video is kept as the latest
frame, and the core's save-state interface lets search tools branch.
"""
import ctypes as c
import hashlib
from pathlib import Path


class _Game(c.Structure):
    _fields_ = [("path", c.c_char_p), ("data", c.c_void_p),
                ("size", c.c_size_t), ("meta", c.c_char_p)]


class Core:
    def __init__(self, core_path, rom_path, workdir):
        self.core = c.CDLL(str(Path(core_path).resolve()))
        self.pixel = 0
        self.buttons = 0          # bitmask of libretro joypad ids for port 0
        self.frame = 0            # frames completed (reference frames are 1-based)
        self.video = None         # (width, height, pitch-stripped bytes)
        self._cbs = []
        self._dirs = str(Path(workdir).resolve()).encode()
        Path(workdir).mkdir(parents=True, exist_ok=True)
        core = self.core

        def reg(name, res, *args):
            def deco(fn):
                cb = c.CFUNCTYPE(res, *args)(fn)
                self._cbs.append(cb)
                getattr(core, "retro_set_" + name)(cb)
                return fn
            return deco

        @reg("environment", c.c_bool, c.c_uint, c.c_void_p)
        def env(cmd, data):
            if cmd in (9, 31):
                c.cast(data, c.POINTER(c.c_char_p))[0] = self._dirs
                return True
            if cmd == 10:
                self.pixel = c.cast(data, c.POINTER(c.c_int))[0]
                return self.pixel in (0, 1, 2)
            if cmd == 3:
                c.cast(data, c.POINTER(c.c_bool))[0] = True
                return True
            return False

        @reg("video_refresh", None, c.c_void_p, c.c_uint, c.c_uint, c.c_size_t)
        def video(ptr, w, h, pitch):
            if ptr and self.want_video:
                stride = w * (4 if self.pixel == 1 else 2)
                self.video = (w, h, b"".join(c.string_at(ptr + i * pitch, stride) for i in range(h)))

        @reg("audio_sample", None, c.c_int16, c.c_int16)
        def audio(l, r):
            pass

        @reg("audio_sample_batch", c.c_size_t, c.c_void_p, c.c_size_t)
        def audio_batch(d, n):
            return n

        @reg("input_poll", None)
        def poll():
            pass

        @reg("input_state", c.c_int16, c.c_uint, c.c_uint, c.c_uint, c.c_uint)
        def state(port, device, index, button):
            if port or device != 1 or index:
                return 0
            return (self.buttons >> button) & 1

        self.want_video = True
        rom = Path(rom_path).read_bytes()
        self._rom = c.create_string_buffer(rom)
        info = _Game(str(Path(rom_path).resolve()).encode(), c.cast(self._rom, c.c_void_p), len(rom), None)
        core.retro_load_game.restype = c.c_bool
        core.retro_get_memory_data.restype = c.c_void_p
        core.retro_get_memory_size.restype = c.c_size_t
        core.retro_serialize_size.restype = c.c_size_t
        core.retro_serialize.restype = c.c_bool
        core.retro_unserialize.restype = c.c_bool
        core.retro_init()
        if not core.retro_load_game(c.byref(info)):
            raise RuntimeError("core rejected cartridge")
        self._set_frame = getattr(core, "tf4_set_frame", None)

    def step(self, buttons=0):
        self.buttons = buttons
        self.frame += 1
        if self._set_frame:
            self._set_frame(self.frame)
        self.core.retro_run()

    def ram(self):
        """Work RAM in 68K byte order."""
        p, n = self.core.retro_get_memory_data(2), self.core.retro_get_memory_size(2)
        raw = c.string_at(p, n)
        out = bytearray(n)
        out[::2], out[1::2] = raw[1::2], raw[::2]
        return bytes(out)

    def ram_sha256(self):
        p, n = self.core.retro_get_memory_data(2), self.core.retro_get_memory_size(2)
        return hashlib.sha256(c.string_at(p, n)).hexdigest()

    def save(self):
        n = self.core.retro_serialize_size()
        buf = c.create_string_buffer(n)
        if not self.core.retro_serialize(buf, n):
            raise RuntimeError("serialize failed")
        return (self.frame, buf.raw)

    def load(self, state):
        frame, raw = state
        buf = c.create_string_buffer(raw, len(raw))
        if not self.core.retro_unserialize(buf, len(raw)):
            raise RuntimeError("unserialize failed")
        self.frame = frame

    def close(self):
        self.core.retro_unload_game()
        self.core.retro_deinit()


def route_buttons(route, frame):
    """Libretro button mask for a 1-based frame of a route file."""
    mask = 0
    for lo, hi, ids in route["input"]:
        if lo <= frame <= hi:
            for b in ids:
                mask |= 1 << b
    return mask
