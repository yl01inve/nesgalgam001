/* main.c -- Game Boy (DMG) version of nesgalgam001.
 *
 * All artwork and text frames are pre-converted by gameboy/tools/build_gb.py
 * from the existing repository assets (art/scenes, art/font, tools/script_zh.py)
 * and stored in banked ROM chunks starting at bank 8.  This file only drives
 * the same state machine as the NES src/game.c:
 *
 *   title (6-heroine picker) -> route beats -> ending[route] -> title
 *   title --(B)--> gallery (296 screens) --(A/START)--> title
 *
 * VRAM layout (LCD off while reloading):
 *   0x8000..  scene tiles, then top-bar overlay tiles, then bottom-box tiles
 *            (<= 256 tiles total, because BG map tile numbers are 8-bit)
 *   0x9800..  BG map, 32x18 visible cells; overlays cover rows 0..1 and 14..17
 *
 * Controls: LEFT/RIGHT change heroine, A/START start, B open gallery,
 * SELECT toggle CPU auto-play.  In dialogue/choice/ending, A/START confirms,
 * directions toggle the choice.  In the gallery LEFT/RIGHT +/-1,
 * UP/DOWN +/-10, A/START return to the title screen.
 */
#include <gbdk/platform.h>
#include <stdint.h>
#include <string.h>
#include "gb_assets.h"

#define LCDC_VAL (LCDCF_ON | LCDCF_BGON | LCDCF_BG8000)

#define ST_TITLE   0u
#define ST_TEXT    1u
#define ST_CHOICE  2u
#define ST_ENDING  3u
#define ST_GALLERY 4u
#define NROUTE     6u

/* --- blob access helpers ------------------------------------------------- */
static uint8_t blob_read8(uint32_t off)
{
    uint8_t bank;
    bank = (uint8_t)(DATA_BASE_BANK + (off >> 14));
    SWITCH_ROM_MBC5(bank);
    return *((volatile const uint8_t *)(0x4000u + (uint16_t)(off & 0x3FFFu)));
}

static uint16_t blob_read16(uint32_t off)
{
    uint16_t lo, hi;
    lo = (uint16_t)blob_read8(off);
    hi = (uint16_t)blob_read8(off + 1u);
    return (uint16_t)(lo | (hi << 8));
}

static uint32_t blob_read32(uint32_t off)
{
    uint32_t v;
    v = (uint32_t)blob_read8(off);
    v |= ((uint32_t)blob_read8(off + 1u) << 8);
    v |= ((uint32_t)blob_read8(off + 2u) << 16);
    v |= ((uint32_t)blob_read8(off + 3u) << 24);
    return v;
}

/* Copy from a 16 KiB banked chunk (always mapped at 0x4000) to RAM/VRAM.
 * memcpy compiles to LDIR in GBDK, so a full screen reload takes ~1 frame. */
static void copy_rom_to_ram(uint32_t off, void *dstv, uint16_t len)
{
    volatile uint8_t *dst;
    dst = (volatile uint8_t *)dstv;
    while (len) {
        uint8_t bank;
        uint16_t inb, avail;
        volatile const uint8_t *src;

        bank = (uint8_t)(DATA_BASE_BANK + (off >> 14));
        inb = (uint16_t)(off & 0x3FFFu);
        avail = (uint16_t)(0x4000u - inb);
        if (avail > len) avail = len;
        SWITCH_ROM_MBC5(bank);
        src = (volatile const uint8_t *)(0x4000u + inb);
        memcpy((void *)dst, (const void *)src, avail);
        off += avail;
        dst += avail;
        len -= avail;
    }
}

static void copy_rom_to_vram(uint32_t off, uint16_t vaddr, uint16_t len)
{
    copy_rom_to_ram(off, (void *)vaddr, len);
}

/* --- blob header offsets ------------------------------------------------- */
static uint32_t screen_tab_off;
static uint32_t text_tab_off;
static uint32_t prog_tab_off;
static uint32_t hud_tab_off;
static uint32_t gal_tab_off;
static uint32_t hint_off;
static uint32_t blank_box_off;
static uint16_t sel_screen[NROUTE];
static uint16_t sel_text[NROUTE];

static void init_offsets(void)
{
    uint8_t i;
    screen_tab_off = blob_read32(10u);
    text_tab_off = blob_read32(14u);
    prog_tab_off = blob_read32(18u);
    hud_tab_off = blob_read32(26u);
    gal_tab_off = blob_read32(30u);
    hint_off = blob_read32(34u);
    blank_box_off = blob_read32(46u);
    {
        uint32_t ss = blob_read32(38u);
        uint32_t st = blob_read32(42u);
        for (i = 0; i < NROUTE; i++) {
            sel_screen[i] = blob_read16(ss + (uint32_t)i * 2u);
            sel_text[i] = blob_read16(st + (uint32_t)i * 2u);
        }
    }
}

static uint32_t screen_rec_off(uint16_t sid, uint8_t mode)
{
    return blob_read32(screen_tab_off + (uint32_t)sid * 8u +
                       (mode ? 4u : 0u));
}

static uint32_t text_rec_off(uint16_t tid)
{
    return blob_read32(text_tab_off + (uint32_t)tid * 4u);
}

static uint32_t hud_rec_off(uint8_t v)
{
    if (v > 99u) v = 99u;
    return blob_read32(hud_tab_off + (uint32_t)v * 4u);
}

static uint32_t gal_rec_off(uint16_t idx)
{
    return blob_read32(gal_tab_off + (uint32_t)idx * 4u);
}

/* --- VRAM loading -------------------------------------------------------- */
static uint16_t nt_scene;
static uint16_t nt_top;
static uint16_t cur_scene;
static uint8_t cur_scene_mode;
static uint32_t cur_top_off;
static uint32_t cur_bottom_off;

static void write_scene(uint16_t sid, uint8_t mode)
{
    uint32_t off;
    off = screen_rec_off(sid, mode);
    nt_scene = blob_read16(off);
    /* 18 rows x 32 cells map (only columns 0..19 are populated). */
    copy_rom_to_vram(off + 2u, 0x9800u, 576u);
    /* Scene tiles at tile number 0. */
    copy_rom_to_vram(off + 2u + 576u, 0x8000u, (uint16_t)(nt_scene * 16u));
}

/* Top frame: 2 tile rows (40 cells), placed at tile index nt_scene. */
static void write_top(uint32_t frame_off)
{
    uint16_t nt, base, idx;
    uint8_t r, c;
    uint8_t cells[40];
    volatile uint8_t *map;

    nt = blob_read16(frame_off);
    nt_top = nt;
    base = nt_scene;
    copy_rom_to_vram(frame_off + 2u + 40u,
                     (uint16_t)(0x8000u + (uint16_t)(base * 16u)),
                     (uint16_t)(nt * 16u));
    copy_rom_to_ram(frame_off + 2u, cells, 40u);
    map = (volatile uint8_t *)0x9800u;
    idx = 0;
    for (r = 0; r < 2u; r++) {
        for (c = 0; c < 20u; c++) {
            map[(uint16_t)r * 32u + c] = (uint8_t)(base + cells[idx]);
            idx++;
        }
    }
}

/* Bottom box: 4 tile rows (80 cells), placed at tile index nt_scene + nt_top. */
static void write_bottom(uint32_t frame_off)
{
    uint16_t nt, base, idx;
    uint8_t r, c;
    uint8_t cells[80];
    volatile uint8_t *map;

    nt = blob_read16(frame_off);
    base = (uint16_t)(nt_scene + nt_top);
    copy_rom_to_vram(frame_off + 2u + 80u,
                     (uint16_t)(0x8000u + (uint16_t)(base * 16u)),
                     (uint16_t)(nt * 16u));
    copy_rom_to_ram(frame_off + 2u, cells, 80u);
    map = (volatile uint8_t *)0x9800u;
    idx = 0;
    for (r = 0; r < 4u; r++) {
        for (c = 0; c < 20u; c++) {
            map[(uint16_t)(14u + r) * 32u + c] = (uint8_t)(base + cells[idx]);
            idx++;
        }
    }
}

static void lcd_on(void)
{
    BGP_REG = 0xE4u;
    LCDC_REG = LCDC_VAL;
}

/* Show a dialogue/select/ending frame: scene rows 2..13, top bar, bottom box. */
static void display_dialog(uint16_t sid, uint32_t top_off, uint32_t bottom_off)
{
    uint8_t scene_changed, top_changed, bottom_changed;

    scene_changed = (uint8_t)((cur_scene != sid) || (cur_scene_mode != 0u));
    top_changed = (uint8_t)(scene_changed || (cur_top_off != top_off));
    bottom_changed = (uint8_t)(scene_changed || top_changed ||
                               (cur_bottom_off != bottom_off));
    if (!scene_changed && !top_changed && !bottom_changed) return;

    LCDC_REG = 0x00u;
    if (scene_changed) {
        write_scene(sid, 0u);
        cur_scene = sid;
        cur_scene_mode = 0u;
    }
    if (top_changed) {
        write_top(top_off);
        cur_top_off = top_off;
        cur_bottom_off = 0xFFFFFFFFUL;
    }
    if (bottom_changed) {
        write_bottom(bottom_off);
        cur_bottom_off = bottom_off;
    }
    lcd_on();
}

/* Update only the dialogue box (choice cursor toggle). */
static void display_bottom_only(uint32_t bottom_off)
{
    if (cur_bottom_off == bottom_off) return;
    LCDC_REG = 0x00u;
    write_bottom(bottom_off);
    cur_bottom_off = bottom_off;
    lcd_on();
}

/* Show a full-screen gallery image: scene rows 2..17 + gallery top bar. */
static void display_gallery(uint16_t sid, uint32_t top_off)
{
    uint8_t scene_changed, top_changed;

    scene_changed = (uint8_t)((cur_scene != sid) || (cur_scene_mode != 1u));
    top_changed = (uint8_t)(scene_changed || (cur_top_off != top_off));
    if (!scene_changed && !top_changed) return;

    LCDC_REG = 0x00u;
    if (scene_changed) {
        write_scene(sid, 1u);
        cur_scene = sid;
        cur_scene_mode = 1u;
        cur_bottom_off = 0xFFFFFFFFUL;
    }
    if (top_changed) {
        write_top(top_off);
        cur_top_off = top_off;
    }
    lcd_on();
}

/* --- input --------------------------------------------------------------- */
static uint8_t prev_keys;

static uint8_t poll_input(void)
{
    uint8_t keys, pressed;
    wait_vbl_done();
    keys = joypad();
    pressed = (uint8_t)(keys & (uint8_t)(~prev_keys));
    prev_keys = keys;
    return pressed;
}

/* --- flow bytecode ------------------------------------------------------- */
static uint32_t flow_pos;

static void flow_start_prog(uint8_t prog)
{
    flow_pos = blob_read32(prog_tab_off + (uint32_t)prog * 4u);
}

static uint8_t flow_next8(void)
{
    uint8_t v;
    v = blob_read8(flow_pos);
    flow_pos++;
    return v;
}

static uint16_t flow_next16(void)
{
    uint16_t lo, hi;
    lo = (uint16_t)flow_next8();
    hi = (uint16_t)flow_next8();
    return (uint16_t)(lo | (hi << 8));
}

/* --- game state ---------------------------------------------------------- */
static uint8_t aff[NROUTE];
static uint8_t game_state;
static uint8_t route;
static uint8_t cursor;
static uint8_t auto_mode;
static uint16_t ch_sel, ch_unsel;
static uint8_t ch_whom, ch_dA, ch_dB;
static uint16_t ch_screen;
static uint16_t gallery_idx;

static void show_select(void)
{
    uint16_t sid;
    sid = sel_screen[route];
    display_dialog(sid, hint_off, text_rec_off(sel_text[route]));
}

static void select_step(uint8_t next)
{
    if (next) {
        route = (uint8_t)((route + 1u) % NROUTE);
    } else {
        route = (uint8_t)((route + NROUTE - 1u) % NROUTE);
    }
    show_select();
}

static void show_text(uint16_t sid, uint16_t tid, uint8_t girl)
{
    uint32_t bot;
    bot = (tid == 0xFFFFu) ? blank_box_off : text_rec_off(tid);
    display_dialog(sid, hud_rec_off(aff[girl]), bot);
}

static void wait_text_or_auto(void)
{
    uint16_t t;
    uint8_t p;
    t = 0;
    for (;;) {
        p = poll_input();
        if (p & J_SELECT) {
            auto_mode ^= 1u;
            p = 0;
        } else if (p) {
            auto_mode = 0u;
        }
        if (p) break;
        if (auto_mode) {
            t++;
            if (t > 90u) break;
        }
    }
}

void main(void)
{
    uint8_t i, p, op;
    uint16_t si, tid, t;

    LCDC_REG = 0x00u;         /* display off while initialising */
    SCX_REG = 0u;
    SCY_REG = 0u;
    WX_REG = 0u;
    WY_REG = 0u;
    BGP_REG = 0xE4u;

    init_offsets();
    for (i = 0; i < NROUTE; i++) {
        aff[i] = 0u;
    }
    auto_mode = 0u;
    route = 0u;
    game_state = ST_TITLE;
    gallery_idx = 0u;
    prev_keys = 0u;

    cur_scene = 0xFFFFu;
    cur_scene_mode = 0xFFu;
    cur_top_off = 0xFFFFFFFFUL;
    cur_bottom_off = 0xFFFFFFFFUL;

    lcd_on();
    wait_vbl_done();

    for (;;) {
        if (game_state == ST_TITLE) {
            show_select();
            t = 0;
            for (;;) {
                p = poll_input();
                if (p & J_SELECT) {
                    auto_mode ^= 1u;
                    p = 0;
                } else if (p) {
                    auto_mode = 0u;
                }
                if (p & J_B) {
                    gallery_idx = 0u;
                    game_state = ST_GALLERY;
                    break;
                }
                if (p & J_RIGHT) {
                    select_step(1u);
                    t = 0;
                    continue;
                }
                if (p & J_LEFT) {
                    select_step(0u);
                    t = 0;
                    continue;
                }
                if (p & (J_A | J_START)) break;
                if (auto_mode) {
                    t++;
                    if ((t % 100u) == 0u) {
                        select_step(1u);
                        if (t >= 600u) break;
                    }
                }
            }
            if (game_state == ST_GALLERY) continue;
            flow_start_prog(route);
            game_state = ST_TEXT;
            continue;
        }

        if (game_state == ST_GALLERY) {
            display_gallery(gallery_idx, gal_rec_off(gallery_idx));
            for (;;) {
                p = poll_input();
                if (p & (J_A | J_START)) {
                    game_state = ST_TITLE;
                    break;
                }
                if (p & J_RIGHT) {
                    gallery_idx++;
                    if (gallery_idx >= GB_N_SCREENS) gallery_idx = 0u;
                } else if (p & J_LEFT) {
                    if (gallery_idx == 0u) {
                        gallery_idx = (uint16_t)(GB_N_SCREENS - 1u);
                    } else {
                        gallery_idx--;
                    }
                } else if (p & J_DOWN) {
                    gallery_idx = (uint16_t)(gallery_idx + 10u);
                    if (gallery_idx >= GB_N_SCREENS) {
                        gallery_idx = (uint16_t)(gallery_idx - GB_N_SCREENS);
                    }
                } else if (p & J_UP) {
                    if (gallery_idx < 10u) {
                        gallery_idx = (uint16_t)(gallery_idx +
                                                 GB_N_SCREENS - 10u);
                    } else {
                        gallery_idx = (uint16_t)(gallery_idx - 10u);
                    }
                } else {
                    continue;
                }
                display_gallery(gallery_idx, gal_rec_off(gallery_idx));
            }
            continue;
        }

        if (game_state == ST_TEXT) {
            op = flow_next8();
            if (op == 0x00u) {
                flow_start_prog((uint8_t)(6u + route));
                game_state = ST_ENDING;
                continue;
            }
            if (op == 0x02u) {
                ch_screen = flow_next16();
                ch_sel = flow_next16();
                ch_unsel = flow_next16();
                ch_whom = flow_next8();
                ch_dA = flow_next8();
                ch_dB = flow_next8();
                cursor = 0u;
                display_dialog(ch_screen, hud_rec_off(aff[ch_whom]),
                               text_rec_off(ch_sel));
                game_state = ST_CHOICE;
                continue;
            }
            si = flow_next16();
            tid = flow_next16();
            show_text(si, tid, route);
            wait_text_or_auto();
            continue;
        }

        if (game_state == ST_CHOICE) {
            t = 0;
            for (;;) {
                p = poll_input();
                if (p & J_SELECT) {
                    auto_mode ^= 1u;
                    p = 0;
                } else if (p) {
                    auto_mode = 0u;
                }
                if (p & (J_A | J_START)) {
                    if (cursor) {
                        aff[ch_whom] = (uint8_t)(aff[ch_whom] + ch_dB);
                    } else {
                        aff[ch_whom] = (uint8_t)(aff[ch_whom] + ch_dA);
                    }
                    break;
                }
                if (p & (J_UP | J_DOWN | J_LEFT | J_RIGHT)) {
                    cursor ^= 1u;
                    display_bottom_only(cursor ? text_rec_off(ch_unsel)
                                               : text_rec_off(ch_sel));
                }
                if (auto_mode) {
                    t++;
                    if (t > 100u) {
                        if (cursor) {
                            aff[ch_whom] = (uint8_t)(aff[ch_whom] + ch_dB);
                        } else {
                            aff[ch_whom] = (uint8_t)(aff[ch_whom] + ch_dA);
                        }
                        break;
                    }
                }
            }
            game_state = ST_TEXT;
            continue;
        }

        if (game_state == ST_ENDING) {
            op = flow_next8();
            if (op == 0x00u) {
                route++;
                if (route >= NROUTE) route = 0u;
                game_state = ST_TITLE;
                continue;
            }
            si = flow_next16();
            tid = flow_next16();
            show_text(si, tid, route);
            wait_text_or_auto();
            continue;
        }
    }
}
