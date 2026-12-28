// Plays the looping part of the board boot animation (the Arduino logo) forever.
#include <Arduino_LED_Matrix.h>
#include "bootanimation.h"
#include "result.h"

const size_t FRAME = 8 * 13;
Arduino_LED_Matrix matrix;
size_t position = 0;

void setup() {
    matrix.begin();
    matrix.setGrayscaleBits(8);
    beginResults();
}

void loop() {
    if (!drawResult(matrix)) {
        matrix.draw(bootanimation.buf_loop + position);
        position += FRAME;
        if (position + FRAME > bootanimation.len_loop) position = 0;
    }
    delay(16);
}
