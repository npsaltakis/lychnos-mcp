// Shows "OK" or "X" for a few seconds when the hub reports how a change went.
#pragma once
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>

const unsigned long RESULT_MS = 3000;
const uint8_t RESULT_LEVEL = 150;

const char RESULT_ART[2][8][14] = {
    {
        ".............",
        "..###..#...#.",
        ".#...#.#..#..",
        ".#...#.#.#...",
        ".#...#.##....",
        ".#...#.#.#...",
        ".#...#.#..#..",
        "..###..#...#.",
    },
    {
        ".............",
        "...#.....#...",
        "....#...#....",
        ".....#.#.....",
        "......#......",
        ".....#.#.....",
        "....#...#....",
        "...#.....#...",
    },
};

volatile int resultKind = 0;  // 0 = nothing, 1 = OK, 2 = X
volatile unsigned long resultSince = 0;

bool showResult(int kind) {
    if (kind != 1 && kind != 2) return false;
    resultSince = millis();
    resultKind = kind;
    return true;
}

void beginResults() {
    Bridge.begin();
    Bridge.provide("show_result", showResult);
}

// Draws the result while it is due. False: the sketch draws its own picture.
bool drawResult(Arduino_LED_Matrix &matrix) {
    if (resultKind == 0) return false;
    if (millis() - resultSince >= RESULT_MS) {
        resultKind = 0;
        return false;
    }
    static uint8_t art[8 * 13];
    int kind = resultKind;
    for (int i = 0; i < 8 * 13; i++) art[i] = RESULT_ART[kind - 1][i / 13][i % 13] == '#' ? RESULT_LEVEL : 0;
    matrix.draw(art);
    return true;
}
