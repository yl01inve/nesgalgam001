/* game.c -- nesgalgam001 game state machine + Chinese dialogue rendering.
 *
 * The MMC5 banking, PackBits screen decode, controller reading and the
 * blob text/flow streamers live in engine.s.  This file drives the game:
 *
 *   title -> route beat 0 -> ... -> /end/ -> ending[route] -> title
 *   title --(B)--> gallery (all 296 screens, wraps) --(A/START)--> title
 *
 * Each beat is read from the flow bytecode in the data blob.  Dialogue is
 * rendered from 64-byte text records (win + 2 lines of resolved glyphs) into
 * the bottom dialogue box using ExRAM mode 1 tiles (palette 3).
 *
 * The title screen shows a "按B圖片回顧" hint (top row).  The gallery draws
 * "圖片回顧" plus a "NNN/296" counter on the top row, then displays every
 * screen in art/nes/screens.json order; LEFT/RIGHT step by one (wrapping),
 * UP/DOWN step by ten.
 *
 * SELECT toggles CPU auto-play.  Affection for the active girl is drawn as
 * "好感度 NN" just above the dialogue box.
 */
#define PPUCTRL   (*(unsigned char*)0x2000)
#define PPUMASK   (*(unsigned char*)0x2001)
#define PPUADDR   (*(unsigned char*)0x2006)
#define PPUDATA   (*(unsigned char*)0x2007)
#define PPUSCROLL (*(unsigned char*)0x2005)
#define MMC5_EXRAMMODE (*(unsigned char*)0x5104)
#define MMC5_CHRWIN    (*(unsigned char*)0x5130)
#define EXRAM ((unsigned char*)0x5C00)

extern void engine_init(void);
extern void engine_load(void);
extern unsigned char engine_poll(void);
extern void engine_text_start(void);
extern unsigned char engine_seq_next(void);
extern void engine_flow_start(void);
extern unsigned char engine_flow_next(void);

extern unsigned int screen_idx;
extern unsigned int text_id;
extern unsigned char flow_prog;
extern unsigned char cur_win;
extern unsigned int title_idx;
extern unsigned char glyph_digits[80];
extern unsigned char glyph_label[24];
extern unsigned char gallery_glyphs[56];
extern unsigned int n_screens;

#define ST_TITLE   0
#define ST_TEXT    1
#define ST_CHOICE  2
#define ST_ENDING  3
#define ST_GALLERY 4
#define NROUTE     6

/* engine_poll() bit mask.  The 6502 read loop shifts the first controller
 * bit (A) up to bit 7, so the physical order is the reverse of the natural
 * "bit0 = A" one.  See the note in src/engine.s.  */
#define PAD_A      0x80u
#define PAD_B      0x40u
#define PAD_SELECT 0x20u
#define PAD_START  0x10u
#define PAD_UP     0x08u
#define PAD_DOWN   0x04u
#define PAD_LEFT   0x02u
#define PAD_RIGHT  0x01u

/* gallery glyph-table indices inside gallery_glyphs[win*14 .. win*14+13] */
#define GAL_LABEL_FIRST 2u   /* "圖片回顧" */
#define GAL_LABEL_N     4u
#define GAL_SLASH       6u   /* '/' */
#define GAL_HINT_N      6u   /* "按B圖片回顧" */

unsigned char aff[6];
unsigned char game_state;
unsigned char route;
unsigned char cursor;
unsigned char auto_mode;
unsigned int  ch_sel, ch_unsel;
unsigned char ch_whom, ch_dA, ch_dB;
unsigned int  ch_screen;
unsigned int  auto_delay;
unsigned int  gallery_idx;

/* ------------------------------------------------------------- drawing */

static void finish_draw(void)
{
    MMC5_EXRAMMODE = 1;
    PPUCTRL = 0;
    PPUSCROLL = 0;
    PPUSCROLL = 0;
    PPUMASK = 0x0E;
}

/* one 16x16 glyph = 2x2 tiles at tile cell (tx,ty) */
static void put_glyph(unsigned char bank, unsigned char tile,
                      unsigned char tx, unsigned char ty)
{
    unsigned int a;
    unsigned int eo;
    unsigned char eb;

    a = (unsigned int)ty * 32u + tx;
    eo = a;
    a += 0x2000u;
    eb = (unsigned char)(0xC0u | (bank & 0x3Fu));
    PPUADDR = (unsigned char)(a >> 8);
    PPUADDR = (unsigned char)a;
    PPUDATA = tile;
    PPUDATA = (unsigned char)(tile + 1u);
    a += 32u;
    PPUADDR = (unsigned char)(a >> 8);
    PPUADDR = (unsigned char)a;
    PPUDATA = (unsigned char)(tile + 2u);
    PPUDATA = (unsigned char)(tile + 3u);
    EXRAM[eo] = eb;
    EXRAM[eo + 1u] = eb;
    EXRAM[eo + 32u] = eb;
    EXRAM[eo + 33u] = eb;
}

/* draw a text record: line 0 at ty=25, line 1 at ty=27, starting tx=1 */
static void draw_text(unsigned int tid)
{
    unsigned char win, nlines, ln, i, nc, bank, tile, ty;

    text_id = tid;
    engine_text_start();
    win = engine_seq_next();
    nlines = engine_seq_next();
    MMC5_CHRWIN = win;
    PPUMASK = 0;
    MMC5_EXRAMMODE = 2;
    for (ln = 0; ln < nlines; ln++) {
        nc = engine_seq_next();
        ty = ln ? 27 : 25;
        for (i = 0; i < nc; i++) {
            bank = engine_seq_next();
            tile = engine_seq_next();
            put_glyph(bank, tile, (unsigned char)(1u + i * 2u), ty);
        }
    }
    finish_draw();
}

/* "好感度 NN" at ty=22, right above the dialogue box */
static void draw_affection(unsigned char girl)
{
    unsigned char win, i, bank, tile, d;
    unsigned int v;

    win = cur_win;
    v = aff[girl];
    if (v > 99u) {
        v = 99u;
    }
    MMC5_CHRWIN = win;
    PPUMASK = 0;
    MMC5_EXRAMMODE = 2;
    for (i = 0; i < 3u; i++) {
        bank = glyph_label[win * 6u + i * 2u];
        tile = glyph_label[win * 6u + i * 2u + 1u];
        put_glyph(bank, tile, (unsigned char)(1u + i * 2u), 22);
    }
    d = (unsigned char)(v / 10u);
    if (d) {
        bank = glyph_digits[win * 20u + d * 2u];
        tile = glyph_digits[win * 20u + d * 2u + 1u];
        put_glyph(bank, tile, 8, 22);
    }
    d = (unsigned char)(v % 10u);
    bank = glyph_digits[win * 20u + d * 2u];
    tile = glyph_digits[win * 20u + d * 2u + 1u];
    put_glyph(bank, tile, 10, 22);
    finish_draw();
}

static unsigned int flow_u16(void)
{
    unsigned int lo = engine_flow_next();
    unsigned int hi = engine_flow_next();
    return lo | (hi << 8);
}

/* ---- gallery / title overlay ---------------------------------------------
 * Both draw into the top nametable row (ty=0, which covers tile rows 0-1),
 * so the artwork below row 1 is never touched.  CHR window ($5130) must
 * already match the screen that engine_load() put on screen; the glyphs were
 * injected into every window by tools/build.py.
 */
static void put_digit(unsigned char d, unsigned char tx, unsigned char ty)
{
    unsigned char bank = glyph_digits[cur_win * 20u + d * 2u];
    unsigned char tile = glyph_digits[cur_win * 20u + d * 2u + 1u];
    put_glyph(bank, tile, tx, ty);
}

static void put_gal(unsigned char chidx, unsigned char tx, unsigned char ty)
{
    unsigned char bank = gallery_glyphs[cur_win * 14u + chidx * 2u];
    unsigned char tile = gallery_glyphs[cur_win * 14u + chidx * 2u + 1u];
    put_glyph(bank, tile, tx, ty);
}

/* "圖片回顧" (left) + "NNN/296" (right) on the top row */
static void draw_gallery_hud(unsigned int idx)
{
    unsigned char i, tx;
    unsigned int total = n_screens;

    if (total == 0u) {
        total = 1u;
    }
    MMC5_CHRWIN = cur_win;
    PPUMASK = 0;
    MMC5_EXRAMMODE = 2;
    for (i = 0; i < GAL_LABEL_N; i++) {
        put_gal((unsigned char)(GAL_LABEL_FIRST + i),
                (unsigned char)(1u + i * 2u), 0u);
    }
    tx = 17u;
    put_digit((unsigned char)(idx / 100u), tx, 0u);
    tx = (unsigned char)(tx + 2u);
    put_digit((unsigned char)((idx / 10u) % 10u), tx, 0u);
    tx = (unsigned char)(tx + 2u);
    put_digit((unsigned char)(idx % 10u), tx, 0u);
    tx = (unsigned char)(tx + 2u);
    put_gal(GAL_SLASH, tx, 0u);
    tx = (unsigned char)(tx + 2u);
    put_digit((unsigned char)(total / 100u), tx, 0u);
    tx = (unsigned char)(tx + 2u);
    put_digit((unsigned char)((total / 10u) % 10u), tx, 0u);
    tx = (unsigned char)(tx + 2u);
    put_digit((unsigned char)(total % 10u), tx, 0u);
    finish_draw();
}

/* "按B圖片回顧" on the title screen */
static void draw_title_hint(void)
{
    unsigned char i;

    MMC5_CHRWIN = cur_win;
    PPUMASK = 0;
    MMC5_EXRAMMODE = 2;
    for (i = 0; i < GAL_HINT_N; i++) {
        put_gal(i, (unsigned char)(1u + i * 2u), 0u);
    }
    finish_draw();
}

#ifdef TEST_BOOT
/* tiny ROM used to screenshot one screen + text record without playing. */
void main(void)
{
    engine_init();
    screen_idx = (unsigned int)TEST_SCREEN;
    engine_load();
#ifdef TEST_TEXT
    draw_text((unsigned int)TEST_TEXT);
    draw_affection(0);
#endif
    for (;;) {
        engine_poll();
    }
}
#else
/* ------------------------------------------------------------- main loop */
void main(void)
{
    unsigned char i, p, op;
    unsigned int si, tid;
    unsigned int t;

    engine_init();
    for (i = 0; i < 6u; i++) {
        aff[i] = 0;
    }
    auto_mode = 1;
    route = 0;
    game_state = ST_TITLE;

    for (;;) {
        if (game_state == ST_TITLE) {
            screen_idx = title_idx;
            engine_load();
            draw_title_hint();
            t = 0;
            for (;;) {
                p = engine_poll();
                if (p & (PAD_SELECT | 0x04u)) {
                    auto_mode ^= 1u;               /* SELECT / legacy */
                    p = 0;
                }
                if (p & (PAD_B | 0x02u)) {         /* B -> gallery */
                    gallery_idx = 0u;
                    game_state = ST_GALLERY;
                    break;
                }
                if (p & (PAD_A | PAD_START | 0x01u | 0x08u)) break;
                if (auto_mode && ++t > 150u) break;
            }
            if (game_state == ST_GALLERY) continue;
            flow_prog = route;
            engine_flow_start();
            game_state = ST_TEXT;
            continue;
        }

        if (game_state == ST_GALLERY) {
            screen_idx = gallery_idx;
            engine_load();
            draw_gallery_hud(gallery_idx);
            for (;;) {
                p = engine_poll();
                if (p & (PAD_A | PAD_START)) {     /* A / START -> title */
                    game_state = ST_TITLE;
                    break;
                }
                if (p & PAD_RIGHT) {               /* RIGHT +1 */
                    gallery_idx++;
                    if (gallery_idx >= n_screens) {
                        gallery_idx = 0u;
                    }
                } else if (p & PAD_LEFT) {         /* LEFT -1 */
                    if (gallery_idx == 0u) {
                        gallery_idx = n_screens - 1u;
                    } else {
                        gallery_idx--;
                    }
                } else if (p & PAD_DOWN) {         /* DOWN +10 */
                    gallery_idx += 10u;
                    if (gallery_idx >= n_screens) {
                        gallery_idx -= n_screens;
                    }
                } else if (p & PAD_UP) {           /* UP -10 */
                    if (gallery_idx < 10u) {
                        gallery_idx += n_screens - 10u;
                    } else {
                        gallery_idx -= 10u;
                    }
                } else {
                    continue;
                }
                screen_idx = gallery_idx;
                engine_load();
                draw_gallery_hud(gallery_idx);
            }
            continue;
        }

        if (game_state == ST_TEXT) {
            op = engine_flow_next();
            if (op == 0x00u) {
                flow_prog = (unsigned char)(6u + route);
                engine_flow_start();
                game_state = ST_ENDING;
                continue;
            }
            if (op == 0x02u) {
                ch_screen = flow_u16();
                ch_sel = flow_u16();
                ch_unsel = flow_u16();
                ch_whom = engine_flow_next();
                ch_dA = engine_flow_next();
                ch_dB = engine_flow_next();
                cursor = 0;
                screen_idx = ch_screen;
                engine_load();
                draw_text(cursor ? ch_unsel : ch_sel);
                draw_affection(ch_whom);
                game_state = ST_CHOICE;
                continue;
            }
            /* TEXT */
            si = flow_u16();
            tid = flow_u16();
            screen_idx = si;
            engine_load();
            if (tid != 0xFFFFu) {
                draw_text(tid);
            }
            draw_affection(route);
            t = 0;
            for (;;) {
                p = engine_poll();
                if (p & 0x04u) {
                    auto_mode ^= 1u;
                    p = 0;
                }
                if (p) break;
                if (auto_mode && ++t > 90u) break;
            }
            continue;
        }

        if (game_state == ST_CHOICE) {
            t = 0;
            for (;;) {
                p = engine_poll();
                if (p & 0x04u) {
                    auto_mode ^= 1u;
                    p = 0;
                }
                if (p & 0x01u) {                   /* A confirms */
                    aff[ch_whom] += cursor ? ch_dB : ch_dA;
                    break;
                }
                if (p & (0x08u | 0x80u)) {         /* START / RIGHT */
                    cursor ^= 1u;
                    draw_text(cursor ? ch_unsel : ch_sel);
                    draw_affection(ch_whom);
                }
                if (auto_mode && ++t > 100u) {
                    aff[ch_whom] += cursor ? ch_dB : ch_dA;
                    break;
                }
            }
            game_state = ST_TEXT;
            continue;
        }

        if (game_state == ST_ENDING) {
            op = engine_flow_next();
            if (op == 0x00u) {
                route++;
                if (route >= NROUTE) {
                    route = 0;
                }
                game_state = ST_TITLE;
                continue;
            }
            si = flow_u16();
            tid = flow_u16();
            screen_idx = si;
            engine_load();
            if (tid != 0xFFFFu) {
                draw_text(tid);
            }
            draw_affection(route);
            t = 0;
            for (;;) {
                p = engine_poll();
                if (p & 0x04u) {
                    auto_mode ^= 1u;
                    p = 0;
                }
                if (p) break;
                if (auto_mode && ++t > 90u) break;
            }
            continue;
        }
    }
}
#endif
