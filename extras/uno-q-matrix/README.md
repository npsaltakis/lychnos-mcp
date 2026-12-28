# LED matrix of the Arduino UNO Q

Optional extras for a Lychnos hub that runs on an Arduino UNO Q. The 13×8 LED matrix shows:

- the Arduino logo animation, or a Christmas tree with twinkling lights and falling snow;
- **OK** for 3 seconds when a light confirms a change, **X** when a change failed. If one of several lights fails,
  X wins. Nothing is shown when a light cannot confirm (e.g. music mode).

## Install (on the board)

```bash
bash extras/uno-q-matrix/install.sh                    # the Arduino logo
bash extras/uno-q-matrix/install.sh tree 2027-01-02    # the tree; the logo comes back on that date
```

The first start compiles the sketch and takes about two minutes. To bring the logo back earlier:
`systemctl --user start matrix-logo.service`.

## How it works

`lychnos_matrix.py` (systemd user service `lychnos-matrix`) reads the activity log in the Lychnos database, read-only,
and writes `result.txt` into the App Lab app folders. `shared/main.py`, the Python side of the running app, sees the
file change and calls `show_result` in the sketch (`shared/result.h`). Lychnos itself needs no change and no token.

It expects the default data folder, `~/.local/share/SmartHomeControl`. The logo animation is Arduino's: it is not in
this repository, the installer copies it from the board's core.
