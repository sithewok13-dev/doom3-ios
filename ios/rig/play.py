#!/usr/bin/env python3
"""DOOM 3 rig: play-through checks that drive.py's tour doesn't make.

  exits     every level's way out: teleport to its target_endlevel, fire what
            fires it in the level (the trigger, or the exit itself), and let
            the game change level by itself (the session's "map", which keeps
            the player's inventory); then check the next level loaded and the
            weapons the player had came with them
  saves     a save from an earlier level loaded while in a later one, a quick
            save and quick load, a save loaded twice
  walk      (a build with -DD3_RIG_BOT only) the player walks, by its own
            usercmds, along the level's AAS from the start to one entity
            after another (items, path corners, lights): reached, stuck, or
            no path (a locked door or a puzzle on the way: skipped)
  features  give all, noclip, notarget, god, timescale 0.5 (slow motion),
            screenshot (the photo), the PDA, every weapon slot, next/previous
            weapon, the flashlight, reload, in a few levels

usage: play.py BIN DATA OUT MODE [--game d3xp] [--maps a,b]

Out (in OUT/MODE): console.log, events.log (errors), report.tsv (one line a
check: level, check, ok/FAIL, detail). Same game-file rules as drive.py:
nothing read from DATA is written anywhere but OUT.
"""
import argparse, atexit, os, re, select, subprocess, sys, time, zipfile

BASE = ("mars_city1 mc_underground mars_city2 admin alphalabs1 alphalabs2 alphalabs3 "
        "alphalabs4 enpro commoutside comm1 recycling1 recycling2 monorail delta1 delta2a "
        "delta2b delta3 delta4 delta5 hell1 caverns1 caverns2 hellhole site3 cpu cpuboss").split()
D3XP = "erebus1 erebus2 erebus3 erebus4 erebus5 erebus6 phobos1 phobos2 phobos3 phobos4 deltax hell".split()
# the order the game plays them in (the exits' nextMap); the last ends the game
ORDER = {"base": "mars_city1 mc_underground mars_city2 admin alphalabs1 alphalabs2 alphalabs3 "
                 "alphalabs4 enpro commoutside comm1 recycling1 recycling2 monorail delta1 delta2a "
                 "delta2b delta3 delta4 hell1 delta5 cpu cpuboss site3 caverns1 caverns2 hellhole".split(),
         "d3xp": D3XP}
ARGS0 = None
# the game's key names that X names otherwise (for xdotool)
XKEYS = {"PGDN": "Next", "PGUP": "Prior", "INS": "Insert"}


class Game:
    """the engine, fed console commands through stdin (in_tty 0)"""

    def __init__(self, a, out):
        self.out = out
        os.makedirs(out, exist_ok=True)
        self.log = open(os.path.join(out, "console.log"), "w", errors="replace")
        self.events = open(os.path.join(out, "events.log"), "a")
        args = ["stdbuf", "-oL", "-eL", a.bin, "+set", "fs_basepath", a.data,
                "+set", "fs_savepath", os.path.join(out, "save"),
                "+set", "in_tty", "0", "+set", "r_fullscreen", "0", "+set", "r_mode", "-1",
                "+set", "r_customWidth", "852", "+set", "r_customHeight", "393",
                "+set", "com_allowConsole", "1", "+set", "logFile", "0", "+set", "g_skipIntro", "1"]
        if a.game:
            args += ["+set", "fs_game", a.game]
        env = dict(os.environ, ALSOFT_DRIVERS="null", ASAN_OPTIONS=os.environ.get(
            "ASAN_OPTIONS", "verify_asan_link_order=0:detect_leaks=1:halt_on_error=0:log_path=" + os.path.join(out, "asan")))
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, env=env, bufsize=0)
        atexit.register(lambda: self.p.poll() is None and self.p.kill())  # no engine left behind
        self.buf = b""
        self.lines = []
        self.nmark = 0
        self.win = None
        self.pump(20)
        self.mark("boot", 300)

    def alive(self):
        return self.p.poll() is None

    def pump(self, t):
        end = time.time() + t
        while True:
            left = end - time.time()
            if left <= 0:
                return
            r, _, _ = select.select([self.p.stdout], [], [], min(left, 0.2))
            if r:
                d = os.read(self.p.stdout.fileno(), 65536)
                if not d:
                    return
                self.buf += d
                while b"\n" in self.buf:
                    ln, self.buf = self.buf.split(b"\n", 1)
                    s = ln.decode("utf-8", "replace")
                    self.log.write(s + "\n")
                    self.lines.append(s)
                    if re.search(r"ERROR|Error:|WARNING: .*(leak|overflow)|Segmentation|AddressSanitizer|signal", s):
                        self.events.write(s + "\n"); self.events.flush()
            elif self.p.poll() is not None:
                return

    def send(self, cmd, t=0.15):
        if not self.alive():
            raise SystemExit("game exited: %s" % self.p.returncode)
        self.log.write("> " + cmd + "\n")
        self.p.stdin.write((cmd + "\n").encode()); self.p.stdin.flush()
        self.pump(t)

    def mark(self, tag, t=120):
        """an echo, waited for: the commands before it are done"""
        self.nmark += 1
        tag = "RIGMARK_%s_%d" % (tag, self.nmark)
        if len(self.lines) > 200000:
            del self.lines[:100000]
        self.send("echo " + tag)
        end = time.time() + t
        while time.time() < end:
            self.pump(0.5)
            if any(l.strip() == tag for l in self.lines[-2000:]):
                return True
            if not self.alive():
                raise SystemExit("game exited: %s" % self.p.returncode)
        self.events.write("TIMEOUT waiting for %s\n" % tag); self.events.flush()
        return False

    def run(self, cmd, t=60):
        """a command and what it printed"""
        self.lines.clear()
        self.send(cmd)
        self.mark("run", t)
        return [l for l in self.lines if not l.startswith("RIGMARK_")]

    def press(self, key, hold=0.12):
        """a key on the game window, as a player's (X test input, through
        the game's bindings to the same impulses the touch controls send)"""
        if self.win is None:
            r = subprocess.run(["xdotool", "search", "--pid", str(self.engine_pid())], capture_output=True, text=True)
            ids = r.stdout.split()
            self.win = ids[-1] if ids else ""
            if self.win:
                subprocess.run(["xdotool", "windowfocus", "--sync", self.win], capture_output=True)
        key = XKEYS.get(key, key)
        subprocess.run(["xdotool", "keydown", key], capture_output=True)
        self.pump(hold)
        subprocess.run(["xdotool", "keyup", key], capture_output=True)
        self.pump(0.05)

    def engine_pid(self):
        # stdbuf execs the engine: the same process
        return self.p.pid

    def wait_for(self, pat, t):
        end = time.time() + t
        while time.time() < end:
            for l in self.lines:
                if re.search(pat, l):
                    return l
            self.pump(0.5)
            if not self.alive():
                return None
        return None

    def script(self, expr, t=1.0):
        """prints a script expression's value (the console's script runs on
        the next game frame), between two markers"""
        self.nmark += 1
        a, b = "RIGVAL_A%d" % self.nmark, "RIGVAL_B%d" % self.nmark
        self.lines.clear()
        self.send("echo " + a)
        self.send("script \"sys.println( %s )\"" % expr)
        self.pump(t)
        self.send("echo " + b)
        self.mark("val", 30)
        try:
            i = [l.strip() for l in self.lines].index(a)
        except ValueError:
            return None
        vals = [l.strip() for l in self.lines[i + 1:] if l.strip() and not l.startswith(("RIGVAL", "RIGMARK", ">"))]
        return vals[0] if vals else None

    def load_map(self, m, t=300):
        self.lines.clear()
        self.send("map game/" + m)
        ok = self.mark("load_" + m, t)
        loaded = any(re.search(r"msec to load game/" + re.escape(m) + r"$", l.strip()) for l in self.lines)
        return ok and loaded

    def quit(self):
        if self.alive():
            try:
                self.send("quit")
            except (BrokenPipeError, SystemExit):
                pass
            self.pump(30)
        try:
            return self.p.wait(60)
        except subprocess.TimeoutExpired:
            return None


class Report:
    def __init__(self, path):
        self.f = open(path, "a")
        self.fails = 0

    def __call__(self, level, check, ok, detail=""):
        if not ok:
            self.fails += 1
        line = "%s\t%s\t%s\t%s" % (level, check, "ok" if ok else "FAIL", detail)
        self.f.write(line + "\n"); self.f.flush()
        print(line, flush=True)


# ------------------------------------------------------------ the level files
def map_entities(data, game, m):
    """the level's entities (key/value dicts), from its .map in the paks
    (read only, nothing kept)"""
    text = None
    for d in (["base"] + ([game] if game else [])):
        dd = os.path.join(data, d)
        if not os.path.isdir(dd):
            continue
        for pk in sorted(f for f in os.listdir(dd) if f.endswith(".pk4")):
            with zipfile.ZipFile(os.path.join(dd, pk)) as z:
                try:
                    text = z.read("maps/game/%s.map" % m).decode("latin-1")
                except KeyError:
                    pass
    ents, cur, depth = [], None, 0
    for ln in (text or "").splitlines():
        s = ln.strip()
        if s == "{":
            depth += 1
            if depth == 1:
                cur = {}
        elif s == "}":
            if depth == 1:
                ents.append(cur)
            depth -= 1
        elif depth == 1:
            mm = re.match(r'"([^"]*)"\s+"([^"]*)"', s)
            if mm:
                cur[mm.group(1)] = mm.group(2)
    return ents


def find_exit(ents):
    """(exit entity, what fires it, nextMap or "" for the end of the game):
    the target_endlevel something in the level targets"""
    cands = []
    for e in ents:
        if e.get("classname", "").lower() != "target_endlevel":
            continue
        n = e.get("name")
        by = [x for x in ents if any(k.startswith("target") and v == n for k, v in x.items())]
        nxt = "" if e.get("endOfGame") == "1" else e.get("nextMap", "").replace("game/", "")
        cands.append((len(by) > 0, e, by[0] if by else None, nxt))
    cands.sort(key=lambda c: not c[0])
    return (cands[0][1], cands[0][2], cands[0][3]) if cands else (None, None, None)


# ------------------------------------------------------------ the checks
SLOTKEYS = "1 2 3 4 5 6 7 8 9 0 F9 F10 F11".split()


def bind_slots(g):
    for i, k in enumerate(SLOTKEYS):
        g.send('bind %s "_impulse%d"' % (k, i), 0.05)
    g.send('bind F12 "_impulse13"', 0.05)   # reload
    g.send('bind PGUP "_impulse15"', 0.05)  # previous weapon
    g.send('bind PGDN "_impulse14"', 0.05)  # next weapon
    g.send('bind INS "_impulse19"', 0.05)   # the PDA


def weapons(g):
    """the weapons the player has: each slot selected in turn (impulse 0-11;
    12 is the PDA), then back to the pistol"""
    have = []
    bind_slots(g)
    prev = g.script("$player1.getCurrentWeapon()", 0.3)
    for i in range(12):
        # (a press the weapon didn't change for, tried twice more: a level
        # can hold the weapon for a moment, as monorail's start does)
        for t in range(3):
            g.press(SLOTKEYS[i])
            g.pump(0.8 + 0.6 * t)
            w = g.script("$player1.getCurrentWeapon()", 0.3)
            if w != prev:
                break
        prev = w
        if w and w.startswith("weapon_") and w not in have:
            have.append(w)
    g.press(SLOTKEYS[1]); g.pump(0.8)
    return have


def settled_weapons(g):
    """the weapons, once the player can hold them: weapons on (the first
    level has them off), a cinematic skipped (Escape, as a player would)"""
    ws = []
    for attempt in range(3):
        g.send('script "$player1.enableWeapon()"'); g.pump(0.5)
        ws = weapons(g)
        if len(ws) >= 2:
            break
        g.press("Escape"); g.pump(4)
    return ws


def errors_since(g, start):
    return [l for l in g.lines[start:] if re.search(r"^(ERROR|.*Error:)|Segmentation", l)]


def exits(g, a, rep):
    order = ORDER[a.game or "base"]
    maps = a.maps.split(",") if a.maps else order
    for m in maps:
        ents = map_entities(a.data, a.game, m)
        ex, by, nxt = find_exit(ents)
        if ex is None:
            rep(m, "exit", False, "no target_endlevel in the map")
            continue
        want = order[order.index(m) + 1] if m in order and order.index(m) + 1 < len(order) else ""
        rep(m, "exit-next", nxt == want, "exit %s -> %s (game order: %s)" % (ex["name"], nxt or "END", want or "END"))
        if not g.load_map(m):
            rep(m, "load", False, "map didn't finish loading")
            continue
        g.send("god"); g.send("notarget"); g.send("give all")
        g.pump(3)
        before = settled_weapons(g)
        g.lines.clear()
        g.send("teleport " + ex["name"])
        g.pump(1.5)
        fired = ex["name"]
        if by is not None and by.get("classname", "").startswith("trigger_"):
            fired = by["name"]
        g.send("trigger " + fired)
        pat = (r"^Map: game/" + re.escape(nxt) + r"\s*$") if nxt else r"----- Game Map Shutdown -----|disconnect"
        hit = g.wait_for(pat, 45)
        if hit is None and fired != ex["name"]:
            rep(m, "exit-trigger", False, "%s (%s) fired, no level change in 45 s: firing the exit" % (fired, by.get("classname")))
            fired = ex["name"]
            g.send("trigger " + fired)
            hit = g.wait_for(pat, 45)
        if hit is None:
            rep(m, "exit", False, "no level change after firing %s" % fired)
            continue
        if not nxt:
            # the end of the game: back to the main menu
            g.pump(10)
            alive = g.alive()
            rep(m, "end-of-game", alive, "the game ended (%s), engine %s" % (fired, "running" if alive else "EXITED %s" % g.p.returncode))
            if not alive:
                return
            continue
        done = g.wait_for(r"msec to load game/" + re.escape(nxt) + r"\s*$", 300)
        if done is None:
            rep(m, "exit", False, "%s didn't finish loading" % nxt)
            continue
        g.mark("after_" + nxt, 60)
        g.pump(5)
        errs = errors_since(g, 0)
        rep(m, "exit", not errs, "%s -> %s by %s%s" % (m, nxt, fired, ("; " + " | ".join(errs[:3])) if errs else ""))
        g.send("god"); g.send("notarget")
        after = settled_weapons(g)
        lost = [w for w in before if w not in after]
        nents = map_entities(a.data, a.game, nxt)
        world = next((e for e in nents if e.get("classname") == "worldspawn"), {})
        # the level's own: weapons off (mc_underground), or taken at the
        # start (hell1, delta5: target_removeweapons)
        meant = ("no_Weapons" if world.get("no_Weapons") == "1" else
                 "target_removeweapons" if any(e.get("classname") == "target_removeweapons" for e in nents) else "")
        rep(nxt, "inventory", not lost or meant, "%d weapons before, %d after%s%s" % (
            len(before), len(after), ("; lost " + " ".join(lost)) if lost else "",
            " (the level has %s: meant)" % meant if meant and lost else ""))


def viewpos(g):
    """the player's position (getviewpos: no script, which a save would
    then hold, see saves)"""
    for l in g.run("getviewpos", 30):
        mm = re.match(r"\(([-\d.]+) ([-\d.]+) ([-\d.]+)\)", l.strip())
        if mm:
            return tuple(float(x) for x in mm.groups())
    return None


def near(p, q, d=16.0):
    return p is not None and q is not None and sum((x - y) ** 2 for x, y in zip(p, q)) ** 0.5 < d


def fmt(p):
    return "(%s)" % " ".join("%.0f" % x for x in p) if p else "?"


def saves(g, a, rep):
    """(no console script in a level before its save: the script command's
    code goes into the level's program, the save lists it as a file called
    "console", and loading the save then fails on it, as in the original
    game)"""
    order = ORDER[a.game or "base"]
    maps = a.maps.split(",") if a.maps else order[:3]
    first, rest = maps[0], maps[1:]
    savedir = os.path.join(g.out, "save", a.game or "base", "savegames")
    if not g.load_map(first):
        rep(first, "load", False, "")
        return
    g.send("god"); g.send("give all"); g.pump(2)
    g.run("savegame early")
    for m in rest:
        if not g.load_map(m):
            rep(m, "load", False, "")
            continue
        g.send("god"); g.pump(2)
        # a save from an earlier level, loaded in a later one
        g.lines.clear()
        g.send("loadgame early")
        ok = g.mark("early", 300) and g.wait_for(r"msec to load game/" + re.escape(first) + r"\s*$", 5) is not None
        g.pump(3)
        errs = errors_since(g, 0)
        rep(m, "load-earlier-save", ok and not errs, "in %s, loaded the save from %s%s" % (m, first, ("; " + errs[0]) if errs else ""))
        # back to the later level, quick save and quick load there
        if not g.load_map(m):
            continue
        g.send("god"); g.pump(2)
        g.send("teleport " + pick_far(g)); g.pump(1.5)
        pos0 = viewpos(g)
        g.run("savegame quick")
        g.send("teleport " + pick_far(g, 1)); g.pump(1.5)
        pos1 = viewpos(g)
        g.lines.clear()
        g.send("loadgame quick")
        ok = g.mark("quick", 300)
        g.pump(2)
        pos2 = viewpos(g)
        errs = errors_since(g, 0)
        rep(m, "quickload", ok and not errs and near(pos2, pos0) and not near(pos1, pos0),
            "saved at %s, moved to %s, back at %s%s" % (fmt(pos0), fmt(pos1), fmt(pos2), ("; " + errs[0]) if errs else ""))
        # the same save, twice in a row
        g.lines.clear()
        g.send("loadgame quick"); g.mark("quick2", 300)
        g.send("loadgame quick"); ok = g.mark("quick3", 300)
        g.pump(2)
        pos3 = viewpos(g)
        errs = errors_since(g, 0)
        rep(m, "quickload-twice", ok and not errs and near(pos3, pos0), "back at %s%s" % (fmt(pos3), ("; " + errs[0]) if errs else ""))
        # a save that fails to load (one with console script in it, which
        # fails before any of the level is restored): then the level must
        # start as any other, not go on restoring that save
        g.send('script "sys.println( 1 )"'); g.pump(0.5)
        g.run("savegame scripted")
        g.lines.clear()
        g.send("loadgame scripted"); g.mark("scripted", 300)
        g.pump(2)
        failed = errors_since(g, 0)
        started = g.load_map(m)
        stale = [l for l in g.lines if "Game Map Init SaveGame" in l]
        g.pump(2)
        alive = g.alive()
        rep(m, "after-failed-load", bool(failed) and started and not stale and alive,
            "the failing save: %s; then map %s: %s%s" % (failed[0] if failed else "NO error",
                                                       m, "loaded" if started else "NOT loaded",
                                                       ", restoring the failed save again" if stale else ""))
        if not alive:
            return
    # last (it can end the engine): a save cut in half
    qs = sorted((os.path.join(savedir, f) for f in os.listdir(savedir) if f.startswith("QuickSave") and f.endswith(".save")),
                key=os.path.getmtime) if os.path.isdir(savedir) else []
    if qs:
        data = open(qs[-1], "rb").read()
        open(os.path.join(savedir, "cut.save"), "wb").write(data[:len(data) // 2])
        g.lines.clear()
        g.send("loadgame cut"); g.mark("cut", 300)
        g.pump(3)
        failed = errors_since(g, 0)
        alive = g.alive()
        if alive:
            alive = g.load_map(rest[-1] if rest else first)
        rep("-", "cut-save", alive, "a save cut in half: %s; engine %s" % (
            failed[0] if failed else "no error", "running, next map loaded" if alive else "ENDED %s" % g.p.poll()))


_far = {}


def pick_far(g, k=0):
    """an entity well into the level, to stand at"""
    lines = g.run("listEntities")
    names = [re.match(r"\s*\d+:\s+\S+\s+\S+\s+(\S+)", l).group(1) for l in lines
             if re.match(r"\s*\d+:\s+\S+\s+(idLight|idPlayerStart|idPathCorner|idTarget\w*)\s", l)]
    if not names:
        return "player1"
    return names[(len(names) // 3 + k * len(names) // 3) % len(names)]


def features(g, a, rep):
    maps = a.maps.split(",") if a.maps else (["mars_city1", "alphalabs1", "delta3", "hell1"] if not a.game else ["erebus1", "phobos2", "hell"])
    for m in maps:
        if not g.load_map(m):
            rep(m, "load", False, "")
            continue
        g.pump(2)
        skip_cinematic(g)
        g.send('script "$player1.enableWeapon()"'); g.pump(0.5)
        g.lines.clear()
        out = g.run("god")
        rep(m, "god", any("godmode ON" in l for l in out), " ".join(out[-1:]))
        g.run("god")
        out = g.run("notarget")
        rep(m, "notarget", any("notarget ON" in l for l in out), " ".join(out[-1:]))
        g.run("notarget")
        g.run("god"); g.run("notarget")
        out = g.run("noclip")
        rep(m, "noclip", any("noclip ON" in l for l in out), " ".join(out[-1:]))
        g.run("noclip")
        g.lines.clear()
        g.send("give all"); g.pump(2)
        have = weapons(g)
        rep(m, "give-all+slots", len(have) >= 8, " ".join(have))
        # next / previous weapon (the touch controls' swipe)
        seen = []
        for imp in [14] * 4 + [15] * 4:
            g.press("PGDN" if imp == 14 else "PGUP"); g.pump(0.9)
            seen.append(g.script("$player1.getCurrentWeapon()", 0.3))
        changes = sum(1 for x, y in zip(seen, seen[1:]) if x != y)
        rep(m, "next/prev-weapon", changes >= 5, " ".join(str(s).replace("weapon_", "") for s in seen))
        g.press("F12"); g.pump(1)  # reload
        # flashlight: whatever F is bound to
        out = g.run("bind f")
        bind = ""
        for l in out:
            mm = re.search(r'"f" = "([^"]*)"', l)
            if mm:
                bind = mm.group(1)
        if bind:
            g.press("f"); g.pump(1.0)
            w = g.script("$player1.getCurrentWeapon()", 0.3)
            rep(m, "flashlight", w == "weapon_flashlight", "F = %s, holding %s" % (bind, w))
            g.press("f"); g.pump(0.5)
        else:
            rep(m, "flashlight", False, "F isn't bound")
        # slow motion: timescale 0.5, game time against wall time, each
        # measured the same way (a read before and after 5 s)
        def rate():
            t0, w0 = g.script("sys.getTime()", 0.2), time.time()
            g.pump(5)
            t1, w1 = g.script("sys.getTime()", 0.2), time.time()
            return (float(t1) - float(t0)) / (w1 - w0)
        try:
            g.send("timescale 0.5"); g.pump(1)
            r_slow = rate()
            g.send("timescale 1"); g.pump(1)
            r_norm = rate()
            # (0.5 game seconds a second; at 1 this machine may not keep up)
            rep(m, "timescale-0.5", 0.4 < r_slow < 0.6 and r_norm > r_slow * 1.3,
                "game s per real s: %.2f slow, %.2f normal" % (r_slow, r_norm))
        except (TypeError, ValueError, ZeroDivisionError):
            g.send("timescale 1")
            rep(m, "timescale-0.5", False, "no game time read")
        # the photo
        shots = os.path.join(g.out, "save", a.game or "base", "screenshots")
        n0 = len(os.listdir(shots)) if os.path.isdir(shots) else 0
        g.send("g_showHud 0"); g.run("screenshot"); g.send("g_showHud 1")
        g.pump(1)
        n1 = len(os.listdir(shots)) if os.path.isdir(shots) else 0
        sizes = [os.path.getsize(os.path.join(shots, f)) for f in os.listdir(shots)] if n1 else []
        rep(m, "screenshot", n1 == n0 + 1 and min(sizes or [0]) > 10000, "%d -> %d files" % (n0, n1))
        # the PDA: open, it's up, close
        g.press("INS"); g.pump(2)
        inpda = g.script("$player1.inPDA()", 0.3)
        g.press("INS"); g.pump(2)
        outpda = g.script("$player1.inPDA()", 0.3)
        rep(m, "pda", inpda == "1" and outpda == "0", "open: %s, closed: %s" % (inpda, outpda))
        errs = errors_since(g, 0)
        rep(m, "no-errors", not errs, " | ".join(errs[:3]))
        g.run("god")


def in_cinematic(g):
    """the view somewhere else than the player's eyes: a cinematic's camera"""
    v = viewpos(g)
    o = g.script("$player1.getWorldOrigin()", 0.3)
    try:
        o = tuple(float(x) for x in o.split())
    except (AttributeError, ValueError):
        return False
    return v is not None and ((v[0] - o[0]) ** 2 + (v[1] - o[1]) ** 2) ** 0.5 > 40


def skip_cinematic(g, tries=4):
    """Escape skips a cinematic, as a player does (only pressed in one)"""
    for t in range(tries):
        if not in_cinematic(g):
            return True
        g.press("Escape"); g.pump(4)
    return not in_cinematic(g)


def walk(g, a, rep):
    maps = a.maps.split(",") if a.maps else ORDER[a.game or "base"]
    for m in maps:
        if not g.load_map(m):
            rep(m, "load", False, "")
            continue
        g.send("god"); g.send("notarget"); g.pump(3)
        skip_cinematic(g)
        lines = g.run("listEntities")
        names = [re.match(r"\s*\d+:\s+\S+\s+\S+\s+(\S+)", l).group(1) for l in lines
                 if re.match(r"\s*\d+:\s+\S+\s+(idItem|idMoveableItem|idPathCorner|idLight|idPDAItem)\s", l)]
        step = max(1, len(names) // max(1, a.goals * 3))
        reached = stuck = nopath = 0
        walked = 0.0
        t0 = time.time()
        # spread over the level first, then the rest (most of a level is
        # behind doors its scripts unlock: "no path" from where the player is)
        spread = names[::step]
        for n in spread + [x for x in names if x not in spread]:
            if reached + stuck >= a.goals or time.time() - t0 > a.budget:
                break
            g.lines.clear()
            g.send("rig_bot " + n)
            hit = g.wait_for(r"RIGBOT (reached|stuck|nopath|noaas|noentity)", 330)
            if hit is None:
                g.send("rig_bot \"\"")
                rep(m, "walk", False, "%s: no answer from the walker" % n)
                break
            if "noaas" in hit:
                rep(m, "walk", False, "no AAS")
                break
            if "reached" in hit:
                reached += 1
                walked += int(hit.split()[-1]) / 1000.0
            elif "stuck" in hit:
                stuck += 1
                rep(m, "walk-stuck", True, hit.strip())
            else:
                nopath += 1
            if not g.alive():
                break
        errs = errors_since(g, 0)
        rep(m, "walk", reached > 0 and not errs and g.alive(),
            "%d reached (%.0f s walking), %d stuck, %d no path%s" % (reached, walked, stuck, nopath,
                                                                    ("; " + errs[0]) if errs else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bin"); ap.add_argument("data"); ap.add_argument("out")
    ap.add_argument("mode", choices=["exits", "saves", "features", "walk"])
    ap.add_argument("--game", default="")
    ap.add_argument("--maps", default="")
    ap.add_argument("--goals", type=int, default=8, help="walk: goals walked to (reached or stuck) a level")
    ap.add_argument("--budget", type=float, default=600, help="walk: seconds a level")
    a = ap.parse_args()
    out = os.path.join(a.out, a.mode)
    rep = Report(os.path.join(out if os.makedirs(out, exist_ok=True) is None else out, "report.tsv"))
    g = Game(a, out)
    try:
        {"exits": exits, "saves": saves, "features": features, "walk": walk}[a.mode](g, a, rep)
    except SystemExit as e:
        rep("-", "engine", False, str(e))
    code = g.quit()
    rep("-", "quit", code == 0, "exit code %s" % code)
    print("fails", rep.fails)


if __name__ == "__main__":
    main()
