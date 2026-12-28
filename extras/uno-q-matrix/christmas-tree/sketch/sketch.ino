// A Christmas tree on the 13x8 LED matrix: twinkling lights, a glowing star, falling snow.
// Every half minute the time and the outdoor temperature go by.
// Brightness goes from 0 to 255 in steps of 32: anything below 32 is off, from 160 up it is full.
#include <Arduino_LED_Matrix.h>
#include <math.h>
#include "result.h"
#include "info.h"

const int W = 13, H = 8;
const int FRAME_MS = 40;
const uint8_t BRANCH = 40, TRUNK = 70, SNOW = 45;
const float LIGHT_MAX = 200, STAR_MIN = 90, STAR_MAX = 230;
const uint8_t NIGHT_MAX = 70;
const unsigned long INFO_EVERY_MS = 30000;

// s = star, t = branch, L = light, k = trunk, . = sky
const char TREE[H][W + 1] = {
    "......s......",
    ".....tLt.....",
    "....Ltttt....",
    ".....ttL.....",
    "....tLttt....",
    "...LttttLt...",
    "..tttLttttL..",
    "......k......",
};

const int FLAKES = 5;
int flakeX[FLAKES];
float flakeY[FLAKES], flakeSpeed[FLAKES];
uint8_t frame[H * W];
unsigned long lastInfo = 0;
Arduino_LED_Matrix matrix;

void newFlake(int i, float y) {
    flakeX[i] = random(W);
    flakeY[i] = y;
    flakeSpeed[i] = random(5, 11) / 100.0f;  // rows per frame
}

float wave(float periodMs, float offset) {   // 0..1..0
    float phase = fmodf(millis() % 600000UL / periodMs + offset, 1.0f);
    return (1.0f - cosf(phase * 6.2831853f)) / 2.0f;
}

void setup() {
    matrix.begin();
    matrix.setGrayscaleBits(8);
    matrix.clear();
    for (int i = 0; i < FLAKES; i++) newFlake(i, random(H));
    beginResults();
    beginInfo();
}

void loop() {
    if (drawResult(matrix)) {
        delay(FRAME_MS);
        return;
    }
    if (infoActive) {
        bool drawn = drawInfo(matrix);
        lastInfo = millis();
        if (drawn) {
            delay(FRAME_MS);
            return;
        }
    } else if (millis() - lastInfo >= INFO_EVERY_MS) {
        lastInfo = millis();
        startInfo();
    }
    uint8_t brightest = isNight() ? NIGHT_MAX : 255;
    for (int y = 0; y < H; y++) {
        for (int x = 0; x < W; x++) {
            char c = TREE[y][x];
            uint8_t v = 0;
            if (c == 's') {
                v = STAR_MIN + (STAR_MAX - STAR_MIN) * wave(3000, 0);
            } else if (c == 'L') {
                float w = wave(1500 + 250 * (x % 4), (x * 5 + y * 3) % 10 / 10.0f);
                v = BRANCH + (LIGHT_MAX - BRANCH) * w * w;
            } else if (c == 't') {
                v = BRANCH;
            } else if (c == 'k') {
                v = TRUNK;
            }
            frame[y * W + x] = v < brightest ? v : brightest;
        }
    }
    for (int i = 0; i < FLAKES; i++) {       // the snow falls behind the tree
        int cell = (int)flakeY[i] * W + flakeX[i];
        if (frame[cell] == 0) frame[cell] = SNOW;
        flakeY[i] += flakeSpeed[i];
        if (flakeY[i] >= H) newFlake(i, 0);
    }
    matrix.draw(frame);
    delay(FRAME_MS);
}
