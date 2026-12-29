# DOOM 3 Linux test rig

The engine as the iPhone runs it (dhewm3, the OpenGL ES 2 renderer, game code
linked in), built for Linux and driven by console commands, to play through
levels, save, load and watch memory. No game files are in this repository:
bring your own copy (`base/pak000.pk4`...`pak008.pk4`, `d3xp/pak000.pk4`,
`pak001.pk4`) and keep it private, out of commits, CI logs and artifacts
(screenshots of the game included).

## Build

```
apt-get install -y libsdl2-dev libopenal-dev libgles-dev libegl-dev libcurl4-openssl-dev zlib1g-dev xvfb
# leak hunting: AddressSanitizer + LeakSanitizer, id's allocator routed to malloc
cmake -G Ninja -S dhewm3/neo -B b-asan -DGLES2=ON -DHARDLINK_GAME=ON -DASAN=ON \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_CXX_FLAGS=-DUSE_LIBC_MALLOC=1 -DCMAKE_C_FLAGS=-DUSE_LIBC_MALLOC=1
# long sessions: as the phone, no sanitizer (memory in use is meaningful)
cmake -G Ninja -S dhewm3/neo -B b-rel -DGLES2=ON -DHARDLINK_GAME=ON -DCMAKE_BUILD_TYPE=RelWithDebInfo
# Resurrection of Evil: a hard-linked build holds one game's code, so RoE
# needs its own (BASE off, with RoE's defines); the builds above run base only
cmake -G Ninja -S dhewm3/neo -B b-xp -DGLES2=ON -DHARDLINK_GAME=ON -DBASE=OFF \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo "-DCMAKE_CXX_FLAGS=-D_D3XP -DCTF"
ninja -C b-asan   # (b-rel, b-xp the same) check its exit code: don't pipe it into tail
```

Run `--game d3xp` with the `b-xp` binary only: the base build loads RoE's
levels with the base game's code (each level's script `main` is missing,
and much else is wrong without an error).

The engine won't run as root: run it as an ordinary user (`useradd -m rig`,
everything it reads outside `/tmp/claude-*`).

## Drive

```
xvfb-run -a -s "-screen 0 852x393x24" python3 ios/rig/drive.py BIN GAMEDIR OUTDIR \
  [--game d3xp] [--maps mars_city1,admin] [--laps 3] [--tele 40] [--dwell 0.6]
```

Per level: `map`, god and notarget, a tour (teleports to evenly picked
entities, which wakes the level and opens its areas), a screenshot (as
CAMERA's photo), `savegame`, `loadgame`. Commands go in through stdin
(`in_tty 0`); `echo RIGMARK_x` after a command shows it is done.

Out: `console.log` (everything), `events.log` (errors, timeouts),
`memory.tsv` (lap, level, point, RSS MB, image MB, time: the same points
every lap, so growth shows), `asan.*` (LeakSanitizer at exit, ASan builds).
Sound: OpenAL Soft's null device (`ALSOFT_DRIVERS=null`).

A player killed on the tour (some kill volumes ignore god mode, RoE's
mostly) leaves nothing to save: events.log then shows `You must be alive`
and `Not playing a game`, and that level's `loadgame` loads the save of the
level before.

## Play-through checks

```
xvfb-run -a -s "-screen 0 852x393x24" python3 ios/rig/play.py BIN GAMEDIR OUTDIR MODE [--game d3xp] [--maps a,b]
```

`exits`: each level's way out (its `target_endlevel`, fired by the trigger
that fires it in the level, or itself): the game changes level by itself,
and the weapons the player had must still be there in the next.
`saves`: an earlier level's save loaded in a later one, quick save and quick
load (the player back where they saved), the same save loaded twice.
`features`: god, notarget, noclip, give all, each weapon slot, next and
previous weapon, reload, the flashlight (whatever F is bound to, as the
app's button), timescale 0.5 (slow motion), the photo, the PDA.
`walk` (a build with `-DCMAKE_CXX_FLAGS=-DD3_RIG_BOT`, which the iOS build
never has: `game/RigBot.h`): the player walks from the level's start to one
entity after another along the level's AAS, by its own usercmds only
(forward, turn, jump), so doors, triggers and physics treat it as a player.
Most of a level is behind doors its scripts unlock: those goals are "no
path" and skipped; "stuck" is a place the walk couldn't get past (the walk
is simple: it doesn't fight, use lifts or solve anything).
Keys go in as a player's would (`xdotool`, installed with
`apt-get install -y xdotool`), through the game's bindings to the impulses
the touch controls send; values come back through the console's `script`
(the whole line in quotes). Out: `OUTDIR/MODE/report.tsv`, a line a check.

## Not covered

The iOS layer (`ios/*.m`, `sys/ios/`) isn't built on Linux: the touch
overlay, menus and photo saving are read, not run. GPU memory isn't
visible here. Timing (lag) on a phone isn't measured here either.
