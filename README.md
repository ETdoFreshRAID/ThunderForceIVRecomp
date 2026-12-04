# Thunder Force IV Recomp

An unofficial, noncommercial native recompilation of the US Sega Genesis release
*Lightening Force: Quest for the Darkstar* (Thunder Force IV). It runs
on macOS arm64, Windows x64 and Linux x64. The source and release
packages are for noncommercial use.

## Bring your own cartridge dump

Use your own unmodified **US MK-1143** dump (1,048,576 bytes). The
launcher verifies its SHA-1 before running it.

```text
SHA-1  ab5bd9ddbfc07d860f44b9c72d098aef2581d1d8
```

Use `shasum -a 1 your.bin` on macOS or Linux, or
`certutil -hashfile your.bin SHA1` on Windows. Select that file when the
launcher opens. Other cartridge revisions require a different build.
The repository and packages contain no ROM, extracted game assets, or game data.
The executable contains instructions translated from the cartridge and needs
the original dump at run time.

## 0.1.22 packages

| Platform | ZIP | First launch |
| --- | --- | --- |
| macOS 13+ on Apple silicon | `ThunderForceIVRecomp-v0.1.22-macos-arm64.zip` | Extract and open `ThunderForceIVRecomp.app`. |
| Windows x64 | `ThunderForceIVRecomp-v0.1.22-win64.zip` | Extract and run `ThunderForceIVRecomp.exe`. Keep `SDL2.dll` and `assets/` beside it. |
| Linux x64 | `ThunderForceIVRecomp-v0.1.22-linux-x64.zip` | Extract and run `./ThunderForceIVRecomp`. Keep `assets/` beside it. Install SDL2 and OpenGL. The current build requires glibc 2.39 or later. |

The Mac app is ad-hoc signed and has no Apple notarization. Verify the
ZIP's SHA-256 against the release checksum before opening it. If macOS
blocks a verified copy, try opening it once, then go to **System Settings
→ Privacy & Security → Open Anyway** and confirm the prompt.
[Apple's first-launch instructions](https://support.apple.com/en-us/102445)

## Controls

| Action | Keyboard | Standard gamepad |
| --- | --- | --- |
| Move | Arrow keys | D-pad |
| Fire | X | Bottom face button |
| Change weapon | C | Left face button |
| Speed | Z | Right face button |
| Start or cartridge pause | Return | Start |
| Settings | Esc | Use the configured menu binding |
| Fullscreen | F11, or Cmd+F on macOS | |
| Fast-forward | Tab | |

Under **Esc → System → Restart game**, press twice to cold-boot the current cartridge. Settings and the smooth/original timing choice carry over. The desktop app requests no controller vibration.

On Linux, install the supplied share/applications and share/icons directories in your XDG data directory and make the extracted executable available on PATH for desktop-menu launching.

Adaptive follows the cartridge’s scrolling map through the water and lava caves. The finite Stage 10 reactor stays centered where its map crosses the plane boundary.

Rebind keyboard and gamepad controls in the launcher's Controls page.

## Display modes

- **Native** keeps the original 4:3 view.
- **16:9** uses a fixed widescreen viewport.
- **Adaptive** follows the window, with up to 512 columns of real stage
  art. It widens when the side planes are ready, including Game Over
  and the fade when the stage has usable side scenery. Text remains
  centered. Menus, score screens, and scenes without usable sides
  keep the original view. Strite’s opening clouds and terrain follow the original scanline scroll
  across both edges. The battleships extend to the bounds of the cartridge’s
  current tile cache. In sections with finite plane art, side columns that
  would cross a scroll-plane boundary use nearby
  backdrop pixels. When a foreground row already crosses that boundary
  inside the original view, it stays within the original width. Black
  bars fill any window space past the usable width.

The 4:3 playfield still defines game logic. Hitboxes and sprite limits follow the original. Objects the cartridge does not
submit before reaching the original edge can still appear there.

## Gameplay timing

The Ruin mech’s extra combat wait is skipped only in smooth timing. The Daser sandstorm extends into both widescreen margins.

Smooth timing is on by default in every view. When the game misses its vertical-blank deadline, Auto lets the 68000 finish a bounded amount of gameplay work. Calm frames keep their cartridge timing. Combat outcomes and sound-effect timing can change. To play a reference recording or experience the cartridge’s slowdown, enable **Esc → Gameplay → Run as original**.

## Building from source

From a clean checkout, initialize the pinned desktop dependencies and apply
the companion patches:

```sh
git submodule update --init segagenesisrecomp recomp-ui
git -C segagenesisrecomp submodule update --init -- external
sh prepare-framework.sh
```

On macOS or Linux, use Git, Make, a C compiler and Python 3.10+ to build
the pinned Genesis Plus GX reference core, then generate the exact release
coverage from your own ROM:

```sh
tools/build-reference.sh build-reference
python3 tools/regenerate-coverage.py build-reference/genesis_plus_gx_libretro.so /path/to/us.bin
```

On macOS use the `.dylib` extension for the reference core. Windows users
can run the fixture-generation steps in WSL from the same checkout, then
use the generated file on native Windows. The helper replays two muted
controller routes from cold boot and checks all 52,669 addresses against
the release digest. It writes the ignored `release-addresses.txt` file.
The build also checks that digest before translating the cartridge into C.

Build with CMake 3.21+ and a C/C++ compiler:

```sh
cmake -S . -B build-native -DCMAKE_BUILD_TYPE=Release -DTF4_ROM=/path/to/us.bin -DTF4_LAUNCHER=ON
cmake --build build-native --config Release
```

On macOS, add `-DTF4_MACOS_BUNDLE=ON -DCMAKE_OSX_DEPLOYMENT_TARGET=13.0`
and supply an SDL2 CMake package. The archive uses static SDL 2.28.5.
On Windows, use Visual Studio 2022 x64, the Windows SDK and x64 zlib,
run `prepare-framework.ps1` in place of the POSIX patch helper, and add
`-A x64` to the CMake configure command. The archived Windows build
uses MinGW-w64 on the same source. Linux needs SDL2 and OpenGL
development packages. The reference core is a separate test tool.

## License and credits

See [LICENSE](LICENSE), [NOTICE.md](NOTICE.md), and
[THIRD-PARTY-LICENSES.md](THIRD-PARTY-LICENSES.md). Thunder Force IV and
its game content belong to their respective owners. This project is
unofficial and independent of Sega or the original developers.
