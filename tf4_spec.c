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
enum { STRITE_SCENERY_EVENTS_BEGIN = 0x064000, STRITE_SCENERY_EVENTS_END = 0x064248 };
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

/* $43F6/$441E select a 16-byte column of metatiles at $FF4000.
 * $447A expands each index to a 4x4 block of name-table entries at
 * $FF0000. The source cursor ends at the right of the 16-strip cache
 * in either direction ($4400/$4428). */
static int first_map_strip;
static int first_cache_column;
static int map_top_row;

static uint16_t map_cell(int strip, int row, int within)
{
    /* Both cartridge strip loaders mask the source byte offset with
     * $0FFF ($43FC/$442E). The map is a 256-strip ring, independent of
     * the smaller VDP cache. */
    unsigned block = glue_peek8(0xff4000u + ((unsigned)strip & 255u) * 16 + row / 4);
    return glue_peek16(0xff0000u + block * 32 + (row % 4 * 4 + within) * 2);
}

static int stream_tile(const GVDP *v, int physical_row, int column, uint16_t *entry)
{
    unsigned within = (unsigned)column & 3;
    int strip = first_map_strip + (column - (int)within) / 4;
    /* $44DA and $453E choose a 32-cell vertical window into the 64-cell
     * metatile map. Check the adjoining cached strip before extending it. */
    int row = (map_top_row + ((physical_row-map_top_row)&31)) & 63;
    int neighbor = column < 0 ? 0 : 15;
    int edge = first_map_strip + neighbor;
    /* Vertical prefetch can replace four rows before the horizontal
     * cursor changes. Both source halves address the same physical row;
     * require all four live edge descriptors to identify its contents. */
    unsigned priority = 0;
    int matches = 1, opposite_matches = 1;
    for (unsigned k = 0; k < 4; ++k) {
        unsigned cell = (first_cache_column + neighbor*4 + k) & 63;
        unsigned addr = 0xc000u + (physical_row*64 + cell)*2;
        unsigned actual = (v->vram[addr]<<8) | v->vram[addr+1];
        matches &= ((actual ^ map_cell(edge,row,k)) & 0x3fff) == 0;
        opposite_matches &= ((actual ^ map_cell(edge,row ^ 32,k)) & 0x3fff) == 0;
        if (!matches && !opposite_matches) return 0;
        if (k == within) priority = actual & 0xc000;
    }
    if (!matches) row ^= 32;
    *entry = (map_cell(strip,row,within) & 0x3fff) | priority;
    return 1;
}

/* Daser's wind is a scrolling, circular foreground plane. Its entire
 * 64x32 table contains palette-2 high-priority sand patterns and holes.
 * Check the live descriptors so finite objects later in the level still
 * use the normal wrap guard. */
static int daser_storm_plane(const GVDP *v)
{
    if ((v->reg[2] & 0x38) != 0x30 || (v->reg[16] & 0x33) != 1)
        return 0;
    int grains = 0;
    for (unsigned pos = 0xc000; pos < 0xd000; pos += 2) {
        unsigned tile = ((unsigned)v->vram[pos] << 8) | v->vram[pos + 1];
        if (tile == 0xc000) continue;
        unsigned id = tile & 0x7ff;
        if ((tile & 0xe000) != 0xc000 ||
            !((id >= 0x3e0 && id <= 0x3ef) || id == 0x3fe || id == 0x3ff))
            return 0;
        grains = 1;
    }
    return grains;
}

/* The reactor is one finite Plane A image. Four flipped cells at the
 * start of a row mirror the same row near its far end. When the map
 * straddles column zero and the strip loader is disabled, this table
 * supplies no unique world-space placement for the duplicated margins. */
static int reactor_crosses_plane_seam(const GVDP *v)
{
    if ((v->reg[2] & 0x38) != 0x30 || (v->reg[16] & 0x33) != 1)
        return 0;
    for (unsigned row = 0; row < 32; ++row) {
        const uint8_t *tiles = v->vram + 0xc000 + row * 128;
        unsigned col = 0;
        for (; col < 4; ++col) {
            unsigned mirror = 56 - col;
            unsigned a = tiles[2*col] * 256u + tiles[2*col+1];
            unsigned b = tiles[2*mirror] * 256u + tiles[2*mirror+1];
            if ((a ^ b) != 0x0800 || (b & 0x7ff) < 0x200 || (b & 0x7ff) >= 0x400)
                break;
        }
        if (col == 4) return 1;
    }
    return 0;
}

/* Presentation and CPU timing are independent settings. */
static int run_as_original;
void tf4_set_original_timing(int enabled) { run_as_original = enabled != 0; }
extern void tf4_allow_catchup(int enabled);
static void prepare_widescreen_frame(uint64_t frame)
{
    int gameplay = glue_peek16(0xfff2fa) == 1 &&
        (int16_t)glue_peek16(0xfff2f0) >= 0 && !glue_peek16(0xfff150) &&
        !glue_peek16(0xfff302);
    tf4_allow_catchup(!run_as_original && gameplay);
    (void)frame;
    const GVDP *v = &g_machine.vdp;
    int extra = gvdp_ws_content_extra(v);
    unsigned stage = glue_peek16(0xFFF0B8);
    if (extra && stage == 9 && !glue_peek16(0xfff26a) && reactor_crosses_plane_seam(v)) {
        gvdp_set_ws_extra(0);
        extra = 0;
    }
    uint32_t next_event = glue_peek32(0xFFF276);
    /* The opening clouds and the green-rock approach are streamed as
     * circular scenery by the Strite script. The later ship sequences reuse
     * the same VRAM tables for finite objects, so keep the normal bounds
     * once the approach script advances. */
    int periodic_scenery = extra && stage == 0 &&
        next_event >= STRITE_SCENERY_EVENTS_BEGIN && next_event <= STRITE_SCENERY_EVENTS_END;
    int storm = extra && stage == 3 && daser_storm_plane(v);
    gvdp_set_ws_periodic_planes(periodic_scenery || storm, periodic_scenery);
    int plane_a_origin = -1;
    if (extra && !periodic_scenery && !storm && (v->reg[2] & 0x38) == 0x30 &&
        (v->reg[16] & 0x33) == 1 && glue_peek16(0xFFF26A)) {
        /* $00444E-$00446A advances the physical column and writes four
         * cells per strip. Forward scrolling writes the rightmost strip.
         * Reverse scrolling writes the leftmost strip. */
        unsigned column_bytes = glue_peek16(0xFFF24A);
        unsigned reverse = glue_peek16(0xFFF266);
        if (column_bytes < 128 && !(column_bytes & 7) && (reverse == 0 || reverse == 0xffff))
            plane_a_origin = (int)((column_bytes * 4 + (reverse ? 0 : 32)) & 511u);
    }
    gvdp_set_ws_plane_a_origin(plane_a_origin);
    unsigned cursor = glue_peek16(0xfff242);
    int mapped = plane_a_origin >= 0 && cursor < 4096 && !(cursor & 15);
    if (mapped) {
        first_map_strip = (int)(cursor / 16) - 15;
        first_cache_column = plane_a_origin / 8;
        map_top_row = (glue_peek16(0xfff140) & 0x1e0) / 8;
    }
    gvdp_set_ws_stream_tile(mapped ? stream_tile : NULL);
    gvdp_set_ws_center_sprite_filter(extra && game_over_backdrop_active()
                                    ? is_game_over_center_sprite : NULL);
    if (s_flyer_x) {
        gvdp_set_host_sprites(NULL, NULL);
        s_flyer_x = 0;
    }
    if (!extra || gvdp_screen_width(v) != 320 ||
        stage != 0 ||                                           /* Strite */
        next_event != STRITE_FLYER_EVENT ||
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

/* The cartridge tests the Start edge at $30F8, sets the pause word at
 * $318C and clears it at $34DE. Let its own handler perform both actions. */
static uint16_t menu_pause_pad(int *request, uint16_t pad)
{
    const uint16_t start = 0x80;
    int paused = glue_peek16(0xfff300) != 0;
    if (!paused && (glue_peek16(0xfff2fa) != 1 || glue_peek16(0xfff2fe) ||
                    glue_peek16(0xfff150) ||
                    glue_peek16(0xfff302) || (int16_t)glue_peek16(0xfff2f0) < 0)) {
        *request = -1;
        return pad;
    }
    /* An edge latched on the last poll may still be awaiting consumption. */
    if (glue_peek8(0xfff123) & start) return pad & ~start;
    if (paused == *request) {
        *request = -1;
        return pad;
    }
    return (glue_peek8(0xfff121) & start) ? (pad & ~start) : (pad | start);
}

/* The one supported image: the US cartridge (MK-1143), as in .recomp.json. */
static const char *const k_rom_sha1[] = { "ab5bd9ddbfc07d860f44b9c72d098aef2581d1d8" };

const GameSpec g_game_spec = {
    .display_name = "Lightening Force: Quest for the Darkstar",
    .ws_zero_mode_scene_active = game_over_backdrop_active,
    .menu_pause_pad = menu_pause_pad,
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
