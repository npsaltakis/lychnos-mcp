// Time and outdoor temperature: the time scrolls past, then the temperature stands still.
// The hub sends both every minute, so the board's Linux side keeps the clock.
#pragma once
#include <Arduino_LED_Matrix.h>
#include <Arduino_RouterBridge.h>

const int NO_TEMPERATURE = 127;
const unsigned long INFO_VALID_MS = 5UL * 60 * 1000;  // without news for this long, show no time at all
const unsigned long SCROLL_MS = 110;                  // per column
const unsigned long TEMPERATURE_MS = 5000;
const uint8_t INFO_DAY = 140, INFO_NIGHT = 70;

const uint8_t DIGITS[10][7] = {
    {7, 5, 5, 5, 5, 5, 7}, {2, 6, 2, 2, 2, 2, 7}, {7, 1, 1, 7, 4, 4, 7}, {7, 1, 1, 7, 1, 1, 7},
    {5, 5, 5, 7, 1, 1, 1}, {7, 4, 4, 7, 1, 1, 7}, {7, 4, 4, 7, 5, 5, 7}, {7, 1, 1, 2, 2, 2, 2},
    {7, 5, 5, 7, 5, 5, 7}, {7, 5, 5, 7, 1, 1, 7},
};
const uint8_t COLON[7] = {0, 0, 1, 0, 1, 0, 0};
const uint8_t MINUS[7] = {0, 0, 0, 3, 0, 0, 0};
const uint8_t DEGREE[7] = {3, 3, 0, 0, 0, 0, 0};

// Written by the bridge thread in one go: bit 31 = set, 20 = night, 11-18 = temperature + 100, 0-10 = minute.
volatile uint32_t infoPacked = 0;
volatile unsigned long infoAt = 0;

struct Strip {
    bool on[7][20];
    int width;
};
Strip timeStrip, temperatureStrip;
bool infoActive = false;
unsigned long infoStarted = 0;

bool setInfo(int minuteOfDay, int temperature, int night) {
    if (minuteOfDay < 0 || minuteOfDay >= 24 * 60) return false;
    if (temperature != NO_TEMPERATURE && (temperature < -99 || temperature > 99)) return false;
    infoAt = millis();
    infoPacked = 1UL << 31 | (uint32_t)(night ? 1 : 0) << 20 | (uint32_t)(temperature + 100) << 11 | (uint32_t)minuteOfDay;
    return true;
}

void beginInfo() { Bridge.provide("set_info", setInfo); }

bool infoFresh() { return infoPacked != 0 && millis() - infoAt < INFO_VALID_MS; }
bool isNight() { return infoFresh() && (infoPacked >> 20 & 1); }

void addGlyph(Strip &strip, const uint8_t *rows, int width) {
    if (strip.width > 0) strip.width++;  // one empty column between glyphs
    for (int y = 0; y < 7; y++) {
        for (int x = 0; x < width; x++) strip.on[y][strip.width + x] = rows[y] >> (width - 1 - x) & 1;
    }
    strip.width += width;
}

// Starts one round. False when there is no recent time to show.
bool startInfo() {
    if (!infoFresh()) return false;
    uint32_t info = infoPacked;
    int minute = info & 0x7FF, temperature = (int)(info >> 11 & 0xFF) - 100;
    timeStrip = Strip();
    addGlyph(timeStrip, DIGITS[minute / 600], 3);
    addGlyph(timeStrip, DIGITS[minute / 60 % 10], 3);
    addGlyph(timeStrip, COLON, 1);
    addGlyph(timeStrip, DIGITS[minute % 60 / 10], 3);
    addGlyph(timeStrip, DIGITS[minute % 10], 3);
    temperatureStrip = Strip();
    if (temperature != NO_TEMPERATURE) {
        int size = temperature < 0 ? -temperature : temperature;
        if (temperature < 0) addGlyph(temperatureStrip, MINUS, 2);
        if (size >= 10) addGlyph(temperatureStrip, DIGITS[size / 10], 3);
        addGlyph(temperatureStrip, DIGITS[size % 10], 3);
        addGlyph(temperatureStrip, DEGREE, 2);
    }
    infoStarted = millis();
    infoActive = true;
    return true;
}

void drawStrip(Arduino_LED_Matrix &matrix, const Strip &strip, int left) {
    static uint8_t picture[8 * 13];
    uint8_t level = isNight() ? INFO_NIGHT : INFO_DAY;
    for (int y = 0; y < 8; y++) {
        for (int x = 0; x < 13; x++) {
            int column = x - left;
            picture[y * 13 + x] = y < 7 && column >= 0 && column < strip.width && strip.on[y][column] ? level : 0;
        }
    }
    matrix.draw(picture);
}

// Draws the round that was started. False once it is over.
bool drawInfo(Arduino_LED_Matrix &matrix) {
    if (!infoActive) return false;
    unsigned long elapsed = millis() - infoStarted;
    int step = elapsed / SCROLL_MS;
    if (step < 13 + timeStrip.width) {
        drawStrip(matrix, timeStrip, 13 - step);
        return true;
    }
    unsigned long scrolled = (13 + timeStrip.width) * SCROLL_MS;
    if (temperatureStrip.width > 0 && elapsed < scrolled + TEMPERATURE_MS) {
        drawStrip(matrix, temperatureStrip, (13 - temperatureStrip.width + 1) / 2);
        return true;
    }
    infoActive = false;
    return false;
}
