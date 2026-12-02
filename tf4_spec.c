#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "game_spec.h"
#include "genesis_runtime.h"
#include "video/genesis_machine.h"

/* All four statically reached STOP sites use SR=$2500. The next accepted
 * level-six interrupt releases STOP. Leave the game fiber parked during
 * every intervening scanline, including any masked H-interrupts. */


void genesis_stop_until_interrupt(uint16_t sr) {
    if (sr != 0x2500) {
        fprintf(stderr, "Unqualified STOP status %04x\n", (unsigned)sr);
        abort();
    }
    extern void tf4_stop_wait(void);
    tf4_stop_wait();
}

/* US cartridge reset, level-four and level-six autovectors. */
static void reset(void) { recomp_call_addr(0x000200u); }
static void hblank(void) { recomp_call_addr(0x00c000u); }
static void vblank(void) {
    recomp_call_addr(0x001a7au);
}

static void trace_frame(uint64_t frame) {
    if (getenv("TF4_TRACE_CPU") && (frame < 6 || (frame >= 138 && frame <= 152)))
        fprintf(stderr, "[tf4-cpu] frame=%llu PC=%06x A0=%08x D7=%08x A7=%08x\n",
                (unsigned long long)frame, g_cpu.PC, g_cpu.A[0], g_cpu.D[7], g_cpu.A[7]);
}

/* Strite's first ordinary type-$0C flyer (US event $064020). The cartridge
 * only activates its object at the world-scroll trigger ($00574E), then
 * emits its first 4x2-cell sprite at x318, y120. The two patterns are loaded
 * during stage setup. Draw a non-interactive approach in the right margin
 * until the cartridge takes over. See evidence/strite-flyer-entrance.md. */
enum {
    STRITE_FLYER_EVENT = 0x064020,
    STRITE_FLYER_LAST_APPROACH_SCROLL = 0x203,
    STRITE_SCROLL_STEP = 5,
    STRITE_FLYER_TOP = 120,
    STRITE_FLYER_WIDTH = 32,
    STRITE_FLYER_HEIGHT = 16,
};
static int s_flyer_x;
static int s_flyer_flip;

static void draw_strite_flyer(void *user, const GVDP *v, const GVDPSpriteLayer *layer)
{
    (void)user;
    int y = layer->line - STRITE_FLYER_TOP;
    if (y < 0 || y >= STRITE_FLYER_HEIGHT || gvdp_screen_width(v) != 320) return;
    int right = layer->offset + gvdp_screen_width(v) + gvdp_ws_content_extra(v);
    if (right > layer->total) right = layer->total;
    int left = layer->offset + s_flyer_x;
    unsigned base_tile = s_flyer_flip ? 0x6E4u : 0x6D6u;
    for (int x = left; x < left + STRITE_FLYER_WIDTH && x < right; ++x) {
        if (layer->opaque[x]) continue;
        unsigned px = (unsigned)(x - left);
        if (s_flyer_flip) px = STRITE_FLYER_WIDTH - 1 - px;
        unsigned tile = base_tile + (px / 8) * 2 + (unsigned)y / 8;
        unsigned address = tile * 32 + ((unsigned)y & 7) * 4 + (px & 7) / 2;
        uint8_t pair = v->vram[address];
        uint8_t ink = (px & 1) ? (uint8_t)(pair & 15) : (uint8_t)(pair >> 4);
        if (!ink) continue;
        layer->index[x] = ink;
        layer->opaque[x] = 1;
        layer->high[x] = 1;
    }
}

/* $00375A clears the stage loop and the overlay timer after the
 * final death. $0035AC advances the timer, then sets the loop to -1
 * before $00313C begins the seven-step fade to black. */
static int game_over_backdrop_active(void)
{
    if ((int16_t)glue_peek16(0xFFF2F0) >= 0) return 0;
    int16_t stage_loop = (int16_t)glue_peek16(0xFFF2FA);
    return stage_loop == 0 ||
           (stage_loop == -1 && glue_peek16(0xFFF2FC) != 0 &&
            glue_peek16(0xFFF148) < 7);
}

/* $0035FA/$00365A submit the eight 2x2-cell letters from the dedicated
 * Game Over tile bank. Keep the whole lettering animation in the center. */
static int is_game_over_center_sprite(uint16_t attr, uint8_t size, int x)
{
    if (size == 5 && (attr & 0xFFE3) == 0xA7E0) return 1;
    /* After the final loss the ship body still blinks at its parked X.
     * It never overlaps the original viewport and must not attach to a
     * nearby boss piece in the widened sprite history. */
    return x == -64 && size == 13 && (attr & 0x7FFF) == 0x0458;
}

/* The cartridge reuses the 512-pixel foreground ring for the Strite and
 * stage-five battleships. Their name tables can contain the remote end of a
 * hull immediately beside its visible end. Keep the whole composite in the
 * authentic window while the battleship table is mapped. The regular
 * scrolling backdrop uses the same plane size, so width alone is not a cue. */
static int widescreen_center_scene(void)
{
    const GVDP *v = &g_machine.vdp;
    enum { BATTLESHIP_PLANE = 0xc000, BATTLESHIP_PLANE_BYTES = 0x1000 };
    if ((v->reg[2] & 0x38) != 0x30 || (v->reg[16] & 0x33) != 1)
        return 0; /* 64 by 32 cells, Plane A at $C000 */

    unsigned stage = glue_peek16(0xfff0b8);
    unsigned hull_bank;
    switch (stage) {
    case 0: hull_bank = 0xa300; break; /* Strite */
    case 4: hull_bank = 0xe300; break; /* Stage 5 */
    default: return 0;
    }

    /* Count mapped high-priority hull cells with the encounter's palette
     * and tile bank. A single tile can vanish while the hull takes damage. */
    unsigned hull_cells = 0;
    for (unsigned i = BATTLESHIP_PLANE; i < BATTLESHIP_PLANE + BATTLESHIP_PLANE_BYTES; i += 2) {
        unsigned entry = ((unsigned)v->vram[i] << 8) | v->vram[i + 1];
        if ((entry & 0xe700u) == hull_bank && ++hull_cells == 16)
            return 1;
    }
    return 0;
}

static void prepare_widescreen_frame(uint64_t frame)
{
    (void)frame;
    const GVDP *v = &g_machine.vdp;
    int extra = gvdp_ws_content_extra(v);
    gvdp_set_ws_center_sprite_filter(extra && game_over_backdrop_active()
                                    ? is_game_over_center_sprite : NULL);
    if (s_flyer_x) {
        gvdp_set_host_sprites(NULL, NULL);
        s_flyer_x = 0;
    }
    if (!extra || gvdp_screen_width(v) != 320 ||
        glue_peek16(0xFFF0B8) != 0 ||                            /* Strite */
        glue_peek32(0xFFF276) != STRITE_FLYER_EVENT ||           /* next event */
        glue_peek16(0xFFF27E) != 0 ||                            /* scroll held */
        glue_peek16(0xFFF226) != STRITE_SCROLL_STEP ||
        glue_peek16(0xFFF228) != 0 ||
        glue_peek16(0xFF8818) != 0)                             /* first object slot */
        return;

    uint32_t scroll = glue_peek32(0xFFF27A);
    if (scroll > STRITE_FLYER_LAST_APPROACH_SCROLL) return;
    unsigned distance = STRITE_FLYER_LAST_APPROACH_SCROLL - scroll;
    if (distance % STRITE_SCROLL_STEP != 0) return;
    unsigned frames_left = distance / STRITE_SCROLL_STEP;
    /* Extend the measured 7/4 px per frame path backwards from x320
     * one frame before the first cartridge sprite at x318. */
    int x = 320 + (int)((7 * frames_left + 2) / 4);
    if (x >= 320 + extra) return;
    s_flyer_x = x;
    s_flyer_flip = (int)(frames_left & 1);
    gvdp_set_host_sprites(draw_strite_flyer, NULL);
}

/* The one supported image: the US cartridge (MK-1143), as in .recomp.json. */
static const char *const k_rom_sha1[] = { "ab5bd9ddbfc07d860f44b9c72d098aef2581d1d8" };

const GameSpec g_game_spec = {
    .display_name = "Lightening Force: Quest for the Darkstar",
    .ws_zero_mode_scene_active = game_over_backdrop_active,
    .ws_center_scene = widescreen_center_scene,
    .on_frame_pre = prepare_widescreen_frame,
    .on_frame_post = trace_frame,
    .short_name = "TF4",
    .expected_rom_crc32 = 0xc8f8c0e0u,
    .expected_rom_size = 1048576u,
    .known_rom_sha1 = k_rom_sha1,
    .num_known_rom_sha1 = 1,
    .call_entry_point = reset,
    .call_vblank = vblank,
    .call_hblank = hblank,
};
