/** @file kettle.c
 *  @brief Small example of the C constructs the tool can draw.
 */
#include "kettle.h"
#include <math.h>
#include <string.h>

#define __weak __attribute__((weak))

static uint8_t s_heat;
static uint8_t s_log[8];

/* Called when the water is cold, another file can replace it. */
__weak void kettle_is_cold(void)
{
}

void kettle_heat(uint8_t percent)
{
    s_heat = percent > 100 ? 100 : percent;
}

/**
 * @brief Cool down in steps and give the number of steps.
 *
 * The first step is always made.
 */
static int cool_down(void)
{
    int steps = 0;
    do {
        s_heat = (uint8_t)floorf(s_heat * 0.5f);
        steps++;
        if (steps > 7) {
            break;
        }
    } while (s_heat > 0);
    return steps;
}

int kettle_run(kettle_mode_t mode, kettle_done_t done)
{
    int result = 0;

    memset(s_log, 0, sizeof(s_log));
    switch (mode) {
        case KETTLE_OFF:
            result = cool_down();
            break;
        case KETTLE_BOIL:
            KETTLE_START();
            /* fall through */
        case KETTLE_KEEP_WARM:
            kettle_heat(40);
            break;
#if defined(WITH_DESCALE)
        case KETTLE_DESCALE:
            kettle_heat(100);
            break;
#endif
        default:
            result = -1;
            goto out;
    }

    if (s_heat == 0) {
        kettle_is_cold();
    }
#ifdef WITH_LOG
    else if (s_heat > 90) {
        s_log[0] = s_heat;
    }
#endif
    while (done == 0)
        ;
    done();
out:
    return result;
}
