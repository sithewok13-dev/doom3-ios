# Play-through results (Linux rig)

What `drive.py` and `play.py` found playing every level of DOOM 3 and
Resurrection of Evil on the Linux rig (the iPhone's engine and GLES2
renderer, RelWithDebInfo, no sanitizer). Doesn't cover: the iOS layer, GPU
memory, timing on a phone, anything an ASan build would show.

## Every level: load, tour, save, load (drive.py, 40 teleports a level)

DOOM 3, 27 of 27: no ERROR, crash, hang or timeout. Load (s): mars_city1
7.2, mc_underground 4.7, mars_city2 3.9, admin 2.3, alphalabs1 3.4,
alphalabs2 3.2, alphalabs3 1.8, alphalabs4 3.2, enpro 4.3, commoutside 4.1,
comm1 4.3, recycling1 4.3, recycling2 3.2, monorail 5.0, delta1 4.3,
delta2a 4.2, delta2b 3.5, delta3 3.7, delta4 2.1, delta5 3.5, hell1 6.0,
caverns1 4.6, caverns2 2.1, hellhole 4.3, site3 5.1, cpu 4.1, cpuboss 3.3.

Resurrection of Evil, 12 of 12 (with the RoE build: see README): no ERROR,
crash or hang. Load (s): erebus1 8.8, erebus2 4.1, erebus3 4.7, erebus4 4.6,
erebus5 5.4, erebus6 6.1, phobos1 6.3, phobos2 5.3, phobos3 5.0, phobos4
2.7, deltax 4.9, hell 5.8. In erebus3, phobos3, deltax and hell the tour's
teleports killed the player (kill volumes god mode doesn't stop); toured
again in noclip (`drive.py --noclip`), all four save and load.

Warnings, all the game data's own (as on PC): sounds, images, guis and
fonts not found, defs and materials defined twice, articulated figures
without af_pose, entities without health, "R_AutospriteDeform" in hell,
monster joints; delta4's trigger calling a script function that doesn't
exist (map_delta4::d4_fadesounds); recycling2's missing broken wall light
model. From the tour itself: "clip model outside world bounds"
(enpro, cpu, cpuboss: teleports out of the world), telefrags.
"idClipModel::FreeTraceModel: tried to free uncached trace model" at every
level's end: harmless, as upstream.

Memory (RSS, one session, every level in turn): DOOM 3 1.27 GB at the
first level to 1.85 GB at the last; RoE 1.40 to 2.03 GB. (The memory
team's subject; noted here only.)

## Level exits (play.py exits)

Each level's target_endlevel fired as the level fires it (its trigger,
else itself), the game changing level by itself: 27 of 27 DOOM 3 exits and
12 of 12 RoE exits go to the right next level; the game's end (hellhole,
hell) goes back to the menu. Weapons (give all, then every slot) come along
to every next level, apart from the levels that take them on purpose:
mc_underground (no_Weapons), hell1 and delta5 (target_removeweapons).

## Saves (play.py saves)

An earlier level's save (mars_city1, erebus1) loaded in a later level
(alphalabs1, delta3; erebus3, phobos2, hell), quick save and quick load
(the player back where saved), the same save loaded twice: all pass.

Found and fixed: a save that fails to load left the session restoring
it into the next level started (new game, level, other save), which then
failed too and ended the game (Session.cpp). A broken save could overrun
the restore's error message buffer (SaveGame.cpp).

A save is written under a temporary name (`.save.tmp`, `.txt.tmp`) and
takes its name only when all of it is on disk: an app killed while saving,
or a full disk, leaves the old save as it was. Rig: the engine killed 0.05 s
into a save over a good one; before, the save was left cut short (8.3 of
9.6 MB) and loading it crashed; now the old save is untouched and loads.

Not fixed: a save cut short some other way still crashes the game when it's
loaded (several readers trust what they read: the level's contacts, the
guis' registers).

Known, as in the original game: a console `script` command in a level
makes that level's saves unloadable ("Couldn't load console").

## Player features (play.py features)

god, notarget, noclip, give all, all 12 (DOOM 3) and 10 (RoE) weapon
slots, next and previous weapon, the flashlight (F, as the app's button),
timescale 0.5 (0.49 to 0.51 game seconds a second), the photo (a PNG of the
view, without the HUD), the PDA: pass in mars_city1, alphalabs1, delta3,
hell1, erebus1, phobos2, hell. The PDA doesn't open in mars_city1 before
reception gives it: meant.

## Walking (play.py walk, rig-only build)

The player walking the AAS by its own usercmds works in open parts of a
level (mars_city1, alphalabs1: 4 goals reached, 4 stuck); most of a level
is behind doors its scripts unlock. A first version.
