cmake_minimum_required(VERSION 3.21)
project(ThunderForceIVRecomp VERSION 0.1.22 LANGUAGES C CXX)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)
set(TF4_ROM "" CACHE FILEPATH "Unmodified US cartridge dump")
file(SHA1 "${TF4_ROM}" input_sha1)
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/.recomp.json" metadata)
string(JSON expected_sha1 GET "${metadata}" original sha1)
if(NOT input_sha1 STREQUAL expected_sha1)
    message(FATAL_ERROR "Unexpected cartridge revision")
endif()

set(coverage_file "${CMAKE_CURRENT_SOURCE_DIR}/release-addresses.txt")
if(NOT EXISTS "${coverage_file}")
    message(FATAL_ERROR "Run tools/regenerate-coverage.py before configuring. See the README.")
endif()
file(SHA256 "${coverage_file}" coverage_sha256)
if(NOT coverage_sha256 STREQUAL "d7ca650b8c4e1f14ad37369c0ad2df4e0029c55cf55eb91f485ad93d385274ba")
    message(FATAL_ERROR "Unexpected release coverage. Regenerate it using the pinned reference core.")
endif()

option(TF4_RUNNER "Build the SDL desktop runner" ON)

set(RECOMP_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/segagenesisrecomp")
set(RUNNER_ROOT "${RECOMP_ROOT}/runner")
set(SDL_BUNDLE "${RUNNER_ROOT}/external/SDL2/SDL2-2.28.5")
if(TF4_RUNNER)
    if(WIN32)
        find_package(SDL2 REQUIRED CONFIG PATHS "${SDL_BUNDLE}/cmake" NO_DEFAULT_PATH)
    else()
        # Diagnostic host builds (macOS/Linux) use the system SDL2.
        find_package(SDL2 REQUIRED CONFIG)
    endif()
endif()
include("${RECOMP_ROOT}/cmake/GenesisRecompGenerated.cmake")
genesisrecomp_runner_sources(runtime TRACE OFF)
genesisrecomp_add_generated_sources(translated tf4 "${CMAKE_CURRENT_SOURCE_DIR}" us.bin ROM_PATH "${TF4_ROM}")

set(TF4_DEFINITIONS INCLUDE_GENERATED_CODE=1 ENABLE_RECOMPILED_CODE=1 OWN_BACKEND=1)
set(TF4_INCLUDES
    "${RUNNER_ROOT}" "${RUNNER_ROOT}/include" "${RUNNER_ROOT}/video"
    "${RUNNER_ROOT}/external/ymfm/src" "${RUNNER_ROOT}/external/superzazu"
    "${RUNNER_ROOT}/external/clowncommon" "${RECOMP_ROOT}/recompiler/src")

if(TF4_RUNNER)
    add_executable(ThunderForceIVRecomp tf4_spec.c ${runtime} ${translated})
    add_dependencies(ThunderForceIVRecomp ${translated_TARGET})
    target_compile_definitions(ThunderForceIVRecomp PRIVATE ${TF4_DEFINITIONS})
    target_include_directories(ThunderForceIVRecomp PRIVATE ${TF4_INCLUDES})
    if(WIN32)
        enable_language(RC)
        target_sources(ThunderForceIVRecomp PRIVATE assets/icon/ThunderForceIV.rc)
        target_include_directories(ThunderForceIVRecomp PRIVATE "${SDL_BUNDLE}/include" "${CMAKE_CURRENT_SOURCE_DIR}/assets/icon")
        if(MSVC)
            target_compile_options(ThunderForceIVRecomp PRIVATE /bigobj /utf-8)
        elseif(MINGW)
            target_compile_options(ThunderForceIVRecomp PRIVATE -Wa,-mbig-obj)
        endif()
        target_link_libraries(ThunderForceIVRecomp PRIVATE SDL2::SDL2main SDL2::SDL2 ws2_32 comdlg32)
        add_custom_command(TARGET ThunderForceIVRecomp POST_BUILD COMMAND ${CMAKE_COMMAND} -E copy_if_different
            "${SDL_BUNDLE}/lib/x64/SDL2.dll" "$<TARGET_FILE_DIR:ThunderForceIVRecomp>")
    else()
        target_link_libraries(ThunderForceIVRecomp PRIVATE SDL2::SDL2)
    endif()
endif()

# R.A.I.D. release front end: the shared recomp-ui pre-boot launcher (first-run
# ROM picker with the SHA-1 cartridge gate, controls, video settings) and the
# in-game settings menu, as the segagenesisrecomp ports ship. No box art: game
# artwork is game data and stays out of the repository.
option(TF4_LAUNCHER "Build the recomp-ui launcher into the desktop runner" OFF)
if(TF4_RUNNER AND TF4_LAUNCHER)
    # FreeType/HarfBuzz only colour netplay-chat emoji; leaving them out keeps
    # the bundle free of glib and friends.
    set(CMAKE_DISABLE_FIND_PACKAGE_Freetype ON)
    include("${CMAKE_CURRENT_SOURCE_DIR}/recomp-ui/recomp_ui.cmake")
    target_include_directories(ThunderForceIVRecomp PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/recomp-ui/src/common")
    recomp_target_launcher_ui(ThunderForceIVRecomp CONSOLE genesis)
    # First run opens in the Adaptive view (widened play that fills the
    # window); the in-game menu's View mode keeps Native 4:3 and fixed 16:9.
    target_compile_definitions(ThunderForceIVRecomp PRIVATE GENESIS_DEFAULT_VIEW_MODE=2)
    # The shared asset set carries Sonic 1's fallback cover; drop it.
    add_custom_command(TARGET ThunderForceIVRecomp POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different
            "${CMAKE_CURRENT_SOURCE_DIR}/assets/icon/icon-1024.png"
            "$<TARGET_FILE_DIR:ThunderForceIVRecomp>/assets/img/starfighter.png"
        COMMAND ${CMAKE_COMMAND} -E rm -f
            "$<TARGET_FILE_DIR:ThunderForceIVRecomp>/assets/img/boxart_sonic1.tga")
endif()

# macOS release: a self-contained, ad-hoc signed .app (engine convention,
# segagenesisrecomp docs/MACOS_APP_BUNDLES.md). Settings and saves live in
# ~/Library/Application Support/GenesisRecomp/TF4/; the ROM is the player's.
option(TF4_MACOS_BUNDLE "Build the desktop runner as a macOS .app" OFF)
if(APPLE AND TF4_RUNNER AND TF4_MACOS_BUNDLE)
    if(TF4_LAUNCHER)
        # recomp-ui stages assets beside the executable; bundled runners read
        # them from Contents/Resources/assets. Move them before signing.
        add_custom_command(TARGET ThunderForceIVRecomp POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E rm -rf "$<TARGET_BUNDLE_CONTENT_DIR:ThunderForceIVRecomp>/Resources/assets"
            COMMAND ${CMAKE_COMMAND} -E copy_directory "$<TARGET_FILE_DIR:ThunderForceIVRecomp>/assets"
                "$<TARGET_BUNDLE_CONTENT_DIR:ThunderForceIVRecomp>/Resources/assets"
            COMMAND ${CMAKE_COMMAND} -E rm -rf "$<TARGET_FILE_DIR:ThunderForceIVRecomp>/assets"
            VERBATIM)
    endif()
    # Release builds link a static SDL2 built for CMAKE_OSX_DEPLOYMENT_TARGET
    # (SDL2_DIR, see README), so nothing needs embedding. A build against
    # Homebrew's shared sdl2-compat also embeds the SDL3 it loads at run time.
    set(_tf4_runtime_libs "")
    if(NOT TARGET SDL2::SDL2-static)
        execute_process(COMMAND brew --prefix sdl3 OUTPUT_VARIABLE _sdl3_prefix
            OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
        if(_sdl3_prefix AND EXISTS "${_sdl3_prefix}/lib/libSDL3.dylib")
            list(APPEND _tf4_runtime_libs "${_sdl3_prefix}/lib/libSDL3.dylib")
        endif()
    endif()
    include("${RECOMP_ROOT}/cmake/GenesisRecompMacOS.cmake")
    set(GENESIS_MACOS_ICON_NAME_PLIST "<key>CFBundleIconName</key><string>Starfighter</string>")
    genesisrecomp_macos_bundle(ThunderForceIVRecomp
        BUNDLE_IDENTIFIER com.buildslop.thunderforceivrecomp
        BUNDLE_NAME ThunderForceIVRecomp
        ICON "${CMAKE_CURRENT_SOURCE_DIR}/assets/icon/ThunderForceIV.icns"
        RESOURCES "${CMAKE_CURRENT_SOURCE_DIR}/assets/icon/macos/Assets.car"
        VERSION "${PROJECT_VERSION}"
        RUNTIME_LIBRARIES ${_tf4_runtime_libs})
endif()
