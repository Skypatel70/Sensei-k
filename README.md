# Sensei-K

Learn karate kata with your webcam. The camera picture stays on your computer.

| Folder | What it is |
| --- | --- |
| [`game`](game/README.md) | Kata Fight, a 3D fighting game that you play by doing the kata |
| [`app`](app/README.md) | Learn mode, which compares your pose with the teacher's, step by step. It also holds the tracking code that the game uses |
| `tracking-test` | Scripts that track a video, split it into steps, and test a webcam |

`game` and `app` must stay next to each other. Both run on Windows: `game\play.bat` and `app\run.bat`.

## A fresh copy does not run yet

The poses that the game and Learn mode score you against were tracked from a copyrighted
video, so they are not in this repository. Without them neither one starts, and most tests
fail. Put these files in place first:

| Folder | Files |
| --- | --- |
| `app/katas/heian_shodan` | `heian_shodan.blueprint.json`, `heian_shodan.landmarks.npz` |
| `game/motions` | `heian_shodan.npz`, `heian_shodan_moves.json`, `heian_shodan_moves.npz` |

`.gitignore` keeps these files, all videos and all webcam recordings out of commits.

## Tests

    python -m pip install -r app/requirements.txt scipy
    cd app && python -m pytest tests
    cd ../game && python -m pytest tests
