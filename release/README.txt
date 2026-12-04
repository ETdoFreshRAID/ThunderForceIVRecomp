Thunder Force IV Recomp 0.1.20
============================
An unofficial, noncommercial native recompilation of the US Sega Genesis
release of Lightening Force: Quest for the Darkstar. The project is
independent of Sega and the original developers.

Bring your own unmodified US MK-1143 cartridge dump (1,048,576 bytes).
SHA-1: ab5bd9ddbfc07d860f44b9c72d098aef2581d1d8
The archive contains no ROM or extracted game assets. The executable
uses a machine translation of cartridge instructions and needs the ROM
at runtime.

Arrows move, X fires, C changes weapon, Z changes speed, Return starts
or pauses, Esc opens settings, and F11 (Cmd+F on Mac) toggles fullscreen.
The launcher supports gamepads and remapping. Choose Native (4:3), fixed
16:9, or Adaptive. Adaptive extends the view when valid side scenery is
available, to a maximum of 512 columns. Menus and narrow-only scenes
remain centered. Enemies the cartridge does not submit offscreen can
still appear at the original boundary.

macOS: Extract and open ThunderForceIVRecomp.app on Apple silicon with
macOS 13+. The ad-hoc signed app is not Apple-notarized. Verify the ZIP
checksum before opening it. If macOS blocks first launch, use Privacy &
Security > Open Anyway after the first attempt and confirm the prompt.
https://support.apple.com/en-us/102445

Windows: Extract and run ThunderForceIVRecomp.exe with SDL2.dll and
assets/ beside it. The x64 build needs the Universal C Runtime.

Linux: Run ./ThunderForceIVRecomp with assets/ beside it. The x64 build
needs glibc 2.39 or newer, a compatible libstdc++, SDL2 and OpenGL.

Source: https://github.com/ETdoFreshRAID/ThunderForceIVRecomp
Original companion code and engine use PolyForm Noncommercial 1.0.0.
See LICENSE, NOTICE and the third-party notices for applicable terms.
These licenses grant no rights to the underlying cartridge content.

Open Esc, then System, then Restart game. Confirm with a second press to return to power-on with the current ROM and timing settings. Controller vibration is disabled.
