/* game.c -- nesgalgam001 minimal game logic (worker A, stage 1).
 *
 * The MMC5 registers, PackBits screen decode and controller reading live in
 * engine.s.  This file only drives the state machine: show a screen, wait for
 * a fresh button press, advance to the next screen and wrap at the end.
 * BPM text / affection / auto-play are scheduled for a later stage.
 */
extern void engine_init(void);
extern void engine_load(void);
extern unsigned char engine_poll(void);
extern unsigned int screen_idx;   /* _screen_idx, defined in engine.s */

#define NSCREENS 296

void main(void)
{
    engine_init();

    screen_idx = 0;
    for (;;) {
        engine_load();

        /* Stay on this screen until any fresh button press arrives. */
        while (engine_poll() == 0) {
        }

        if (++screen_idx >= NSCREENS) {
            screen_idx = 0;
        }
    }
}
