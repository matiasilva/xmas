/* Host test for app.c: plays button presses into it frame by frame, the way
 * main.c does, and checks what it does. Run with make test, which builds it
 * with a short AUTO_OFF_FRAMES. */
#include <stdio.h>
#include <stdlib.h>

#include "app.h"

static unsigned checks;

#define CHECK(what) \
    do { \
        checks++; \
        if (!(what)) { \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #what); \
            exit(1); \
        } \
    } while (0)

static bool awake; /* false: stopped, waiting for a press */

/* main.c's loop: stopped until the button goes down, then one call a frame. */
static void frames(unsigned count, bool button_down)
{
    while (count--) {
        if (!awake && !button_down)
            continue;
        awake = app_frame(button_down);
        for (unsigned c = 0; c < CH_COUNT; c++) {
            CHECK(app_duty(c) <= 128);
            CHECK(app_lit() || app_duty(c) == 0);
        }
    }
}

static unsigned total_duty(void)
{
    unsigned sum = 0;

    for (unsigned c = 0; c < CH_COUNT; c++)
        sum += app_duty(c);
    return sum;
}

int main(void)
{
    /* Starts off, and stays stopped with no press. */
    frames(100, false);
    CHECK(!awake && !app_lit());

    /* A press that is too short does not turn it on. */
    frames(LONG_PRESS_FRAMES - 1, true);
    CHECK(awake && !app_lit());
    frames(1, false);
    CHECK(!awake && !app_lit());

    /* A long press turns it on, and holding on does nothing more. */
    frames(LONG_PRESS_FRAMES, true);
    CHECK(app_lit() && app_pattern() == 0);
    frames(200, true);
    CHECK(app_lit() && app_pattern() == 0);
    frames(5, false);
    CHECK(app_lit() && app_pattern() == 0);

    /* Short presses step through the five patterns and wrap. */
    for (unsigned n = 1; n <= 5; n++) {
        frames(3, true);
        frames(3, false);
        CHECK(app_lit() && app_pattern() == n % 5);
    }

    /* Every pattern lights something within its first 4 s. */
    for (unsigned n = 0; n < 5; n++) {
        unsigned most = 0;

        for (unsigned f = 0; f < 128; f++) {
            frames(1, false);
            if (total_duty() > most)
                most = total_duty();
        }
        CHECK(most > 0);
        frames(3, true);
        frames(3, false);
    }
    CHECK(app_pattern() == 0);

    /* Cascade: the bottom peaks 36 frames after the top, and the lower pair
     * stays together. */
    frames(3, true);
    frames(1, false);
    CHECK(app_pattern() == 1);
    {
        int top_peak = -1;

        for (int f = 0; f < 128; f++) {
            frames(1, false);
            CHECK(app_duty(CH_LOWER_LEFT) == app_duty(CH_LOWER_RIGHT));
            if (app_duty(CH_TOP) == 128 && top_peak < 0)
                top_peak = f;
            if (top_peak >= 0 && f == top_peak + 36)
                CHECK(app_duty(CH_BOTTOM) == 128 && app_duty(CH_TOP) == 0);
        }
        CHECK(top_peak >= 0);
    }

    /* A long press turns it off; it stops once the button is let go, and
     * the pattern is remembered. */
    frames(LONG_PRESS_FRAMES, true);
    CHECK(!app_lit() && awake && total_duty() == 0);
    frames(50, true);
    CHECK(!app_lit() && awake);
    frames(2, false);
    CHECK(!awake);
    frames(LONG_PRESS_FRAMES, true);
    CHECK(app_lit() && app_pattern() == 1);
    frames(1, false);

    /* Auto-off, counted from the last press. */
    frames(AUTO_OFF_FRAMES - 10, false);
    CHECK(app_lit());
    frames(3, true);
    frames(1, false);
    CHECK(app_lit() && app_pattern() == 2);
    frames(AUTO_OFF_FRAMES - 10, false);
    CHECK(app_lit());
    frames(20, false);
    CHECK(!app_lit() && !awake && total_duty() == 0);

    printf("ok: %u checks\n", checks);
    return 0;
}
