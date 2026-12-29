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
ninja -C b-asan   # check its exit code: don't pipe it into tail
```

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

## Not covered

The iOS layer (`ios/*.m`, `sys/ios/`) isn't built on Linux: the touch
overlay, menus and photo saving are read, not run. GPU memory isn't
visible here. Timing (lag) on a phone isn't measured here either.
