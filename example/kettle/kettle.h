/** @file kettle.h
 *  @brief Interface of the kettle.
 */
#ifndef KETTLE_H
#define KETTLE_H

#include <stdint.h>

#define KETTLE_START() kettle_heat(100)

typedef enum { KETTLE_OFF, KETTLE_KEEP_WARM, KETTLE_BOIL, KETTLE_DESCALE } kettle_mode_t;
typedef void (*kettle_done_t)(void);

/** @brief Set the heat in percent, limited to 100. */
void kettle_heat(uint8_t percent);
int kettle_run(kettle_mode_t mode, kettle_done_t done);
void kettle_is_cold(void);

#endif /* KETTLE_H */
