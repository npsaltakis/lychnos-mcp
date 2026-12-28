// Time and outdoor temperature, round after round. A single dot means: no news from the hub.
#include <Arduino_LED_Matrix.h>
#include "result.h"
#include "info.h"

Arduino_LED_Matrix matrix;

void setup() {
    matrix.begin();
    matrix.setGrayscaleBits(8);
    beginResults();
    beginInfo();
}

void loop() {
    if (!drawResult(matrix) && !drawInfo(matrix) && !startInfo()) {
        static uint8_t dot[8 * 13];
        dot[7 * 13 + 12] = 40;
        matrix.draw(dot);
    }
    delay(30);
}
