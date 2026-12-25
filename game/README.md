# Sensei-K: Kata Fight

A 3D fight that follows the kata. Your webcam moves the fighter in white. Nothing is
recorded or sent anywhere, unless you start `play_debug.bat`.

- `watch_demo.bat`: the animated moves play the game. The webcam stays off.
- `play.bat`: you play. Step back until your whole body shows, then take the ready stance.
- `play_debug.bat`: like `play.bat`, but it saves the webcam picture (no sound), your joints and
  why each move did or did not count, in `recordings`. It stops after 5 minutes. Nothing is sent anywhere.

The way you face in the ready stance is the front: face the camera. The fight is the whole
Heian Shodan, 21 moves against eight enemies who come one by one:

1. Left: left down block, right lunge punch.
2. Right: right down block, right hammer fist, left lunge punch.
3. Front: left down block, right and left rising block, right rising block with kiai.
4. Right: left down block, right lunge punch.
5. Left: right down block, left lunge punch.
6. Behind you: left down block, three lunge punches, the last with kiai.
7. Left: left knife-hand block, then right knife-hand block to the front left corner.
8. Right: right knife-hand block, then left knife-hand block to the front right corner.

Then step back into the ready stance. The last move against each enemy brings it down, also when it
is called a block: the rising block goes to the jaw, the knife hand to the body. An enemy that
falls gives you 10 health back.

Who comes and how is different each time: five enemies with their own entrance, four
attacks (front kick, roundhouse, side kick, lunge punch; a punch to the face for the rising
blocks), three stances and five falls, all
drawn so that nothing repeats before everything has been seen. Every attack is one that
the block of that step really stops. Move early and the enemy cuts the entrance short.
From the second fight on the entrances are quicker.

## What happens when

| You | The game |
| --- | --- |
| Right move, good form | Full block or hit, and the kata goes on |
| Right move, weak posture | The enemy stays up and you get one thing to fix |
| Wrong direction | A red arrow points the way and you get more time |
| Too slow | The enemy attacks slowly; you can still block. If it lands you lose health and the same move starts again |
| Three misses on one move | The teacher shows the move, then the enemy waits for you |
| Not moving, or out of view | Pause, until you take the ready stance |

| Level | Enemy waits | Attack takes | A hit costs | Your form |
| --- | --- | --- | --- | --- |
| Beginner | for ever | | nothing | a high, short stance is fine |
| Normal | 6 s | 3 s | 15 | clearly bent front knee, long stance |
| Master | 1.6 s | 0.9 s | 25 | like the teacher |

While you fight, the list over the camera picture shows what the game still needs, red until it is
right: it sees you, the direction, the arm that does the move, the front foot, and the form. In the
camera picture the red limbs are the ones to change. The moves carry you to both sides, and three
steps forward and back. In a small room, go back to your place after a move; only the pose counts,
not where you stand. With your back to the camera your body hides your arms. For those four moves
the game goes by the way you face, your front foot and what it can see, and shows the arms from the animation.
The rules for this are in `sensei_fight/judge.py`.

Keys: 1, 2, 3 level. R start again. N skip a move. V voice. F full screen. Esc quit.
Options: `play.bat --camera 1`, `--you "clip.mp4"`, `--difficulty Master`.

## How it is made

Python (`sensei_fight`) tracks you with Learn mode's tracking code from the `app` folder next to
this one, and keeps the rules (`fight.py`). Godot (`godot`) only draws what it is told.
`fights.json` says which kata steps belong to which enemy, so more moves can be added there.

The fighter does not copy the camera picture by picture, which looks shaky. It plays
animated moves as far along as your own body is (`sensei_fight/motion.py`). They are made by
`tools/animate.py` from the rules of the form: stance length and width, hips square or half turned,
where every fist starts and ends. Feet stay locked to the floor, legs and arms are solved from hips,
feet and fists (inverse kinematics), with smooth curves in between. A limb that is clearly somewhere else for
a quarter of a second shows as you hold it. Your score always comes from your tracked body.

To change a move, edit `STEPS`, `ARMS` or the stances in `tools/animate.py` and run it. The rules
compare you with the same poses as a webcam sees them: halfway between this fighter tracked through a
virtual webcam (`motions/camera_poses.json`) and the filmed teacher.

Tests: `python -m pytest tests`. Pictures without a camera: `tests/record.py`, then `godot/replay.tscn`
(`--entry=`, `--attack=`, `--stance=` and `--fall=` choose what is seen).

## Licenses

- Godot 4.7.2: MIT. Downloaded on the first run, not included here.
- `motions/recorded.json`: the enemies' attacks, entrances, stances and most of their falls are real recorded people. The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217. CMU says it is "free for use in research and commercial projects worldwide". The files came from the copy at github.com/una-dinosauria/cmu-mocap. Made by `tools/recorded.py`.
- `godot/fighter.glb`: the body comes from MakeHuman's base mesh, CC0. Made by `tools/build_fighter.py`.
- Sounds (`tools/make_sounds.py`) and the dojo (`godot/dojo.gd`) are made by code here.
- Sparks, dust and trails are in `godot/effects.gd`. The freeze and slow motion on a hit are `_hit_stop` in `godot/main.gd`; how the enemy answers your move is `meet` in `godot/enemy.gd`.
- The recorded teacher's poses, half of what the scoring compares with, are in `app/katas` and `motions`. They come from a
  copyrighted video, so replace them with your own recording before publishing.
