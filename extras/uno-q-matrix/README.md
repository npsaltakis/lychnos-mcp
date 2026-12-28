# LED matrix of the Arduino UNO Q

Optional extras for a Lychnos hub that runs on an Arduino UNO Q. The 13×8 LED matrix shows:

- the **time** scrolling past and then the **outdoor temperature**, over and over; or a Christmas tree with twinkling
  lights and falling snow, where they go by every half minute; or the Arduino logo animation;
- **OK** for 3 seconds when a light confirms a change, **X** when a change failed. If one of several lights fails,
  X wins. Nothing is shown when a light cannot confirm (e.g. music mode).

The clock and the tree are dimmed from 22:00 to 07:00.

## Install (on the board)

```bash
bash extras/uno-q-matrix/install.sh                    # time and temperature
bash extras/uno-q-matrix/install.sh logo               # the Arduino logo
bash extras/uno-q-matrix/install.sh tree 2027-01-02    # the tree; the clock takes over on that date
```

The first start of each picture compiles its sketch and takes about two minutes. To end the tree earlier:
`systemctl --user start matrix-after-tree.service`.

## How it works

`lychnos_matrix.py` (systemd user service `lychnos-matrix`) reads the Lychnos database, read-only, and writes two small
files into the App Lab app folders: `result.txt` after each change of a light, and `info.txt` every minute.
`shared/main.py`, the Python side of the running app, passes them on to the sketch (`shared/result.h`,
`shared/info.h`), which does all the drawing on the microcontroller. Lychnos itself needs no change and no token.

- The temperature comes from Open-Meteo every 30 minutes, for the location set in Lychnos. Without a location, or
  when it is more than two hours old, only the time is shown.
- No time is written until the board has synchronised its clock. If the news stops for five minutes, the clock shows a
  single dot instead of a wrong time.

It expects the default data folder, `~/.local/share/SmartHomeControl`. The logo animation is Arduino's: it is not in
this repository, the installer copies it from the board's core.
