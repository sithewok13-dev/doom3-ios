#!/usr/bin/env python3
"""DOOM 3 rig driver: runs dhewm3 (Linux, GLES2 renderer under Xvfb) and
feeds console commands through stdin (in_tty 0). Tours levels: map, god,
teleports to entities (wakes and opens the level), saves, loads, photos;
samples memory (RSS, images, sounds) at the same points every lap.

usage: drive.py BIN DATA OUT [--game d3xp] [--laps N] [--maps a,b] [--tele N]
"""
import argparse, os, re, select, subprocess, sys, time

ap = argparse.ArgumentParser()
ap.add_argument("bin"); ap.add_argument("data"); ap.add_argument("out")
ap.add_argument("--game", default="")
ap.add_argument("--laps", type=int, default=1)
ap.add_argument("--maps", default="")
ap.add_argument("--tele", type=int, default=40, help="entities visited per map")
ap.add_argument("--dwell", type=float, default=0.6, help="seconds at each entity")
ap.add_argument("--timeout", type=float, default=600)
ap.add_argument("--noclip", action="store_true", help="tour in noclip (kill volumes then don't touch the player)")
ap.add_argument("--speeds", type=float, default=0, help="seconds of com_speeds averaged at each sample")
ap.add_argument("--saveloops", type=int, default=1, help="save/load cycles per level")
ap.add_argument("--kill", action="store_true", help="die (kill) and load the save, each level")
ap.add_argument("--soak", type=float, default=0, help="minutes of game time to stay in the first map, sampling every --every")
ap.add_argument("--every", type=float, default=1, help="soak: game minutes between samples")
ap.add_argument("--timescale", type=float, default=1, help="soak: timescale")
ap.add_argument("--spawn", default="", help="soak: monsters to spawn near the player each sample, comma separated")
ap.add_argument("--stopat", default="", help="LAP:LEVEL:POINT: kill -9 the game right after that sample (for heap profilers: what is live then)")
ap.add_argument("--set", action="append", default=[], help="extra cvar NAME=VALUE at start")
a = ap.parse_args()

BASE = ("mars_city1 mc_underground mars_city2 admin alphalabs1 alphalabs2 alphalabs3 "
        "alphalabs4 enpro commoutside comm1 recycling1 recycling2 monorail delta1 delta2a "
        "delta2b delta3 delta4 delta5 hell1 caverns1 caverns2 hellhole site3 cpu cpuboss").split()
D3XP = "erebus1 erebus2 erebus3 erebus4 erebus5 erebus6 phobos1 phobos2 phobos3 phobos4 deltax hell".split()
maps = a.maps.split(",") if a.maps else (D3XP if a.game == "d3xp" else BASE)

os.makedirs(a.out, exist_ok=True)
log = open(os.path.join(a.out, "console.log"), "w", errors="replace")
mem = open(os.path.join(a.out, "memory.tsv"), "a")
events = open(os.path.join(a.out, "events.log"), "a")

args = ["stdbuf", "-oL", "-eL", a.bin, "+set", "fs_basepath", a.data, "+set", "fs_savepath", os.path.join(a.out, "save"),
        "+set", "in_tty", "0", "+set", "r_fullscreen", "0", "+set", "r_mode", "-1",
        "+set", "r_customWidth", "852", "+set", "r_customHeight", "393",
        "+set", "com_allowConsole", "1", "+set", "logFile", "0", "+set", "g_skipIntro", "1"]
if a.game:
    args += ["+set", "fs_game", a.game]
for kv in a.set:
    k, v = kv.split("=", 1)
    args += ["+set", k, v]
env = dict(os.environ, ALSOFT_DRIVERS="null", ASAN_OPTIONS=os.environ.get(
    "ASAN_OPTIONS", "verify_asan_link_order=0:detect_leaks=1:halt_on_error=0:log_path=" + os.path.join(a.out, "asan")))
p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                     env=env, bufsize=0)
buf = b""
lines = []
nmark = 0

def pump(t):
    global buf
    end = time.time() + t
    while True:
        left = end - time.time()
        if left <= 0:
            return
        r, _, _ = select.select([p.stdout], [], [], min(left, 0.2))
        if r:
            d = os.read(p.stdout.fileno(), 65536)
            if not d:
                return
            buf += d
            while b"\n" in buf:
                ln, buf = buf.split(b"\n", 1)
                s = ln.decode("utf-8", "replace")
                log.write(s + "\n")
                lines.append(s)
                # (a player killed on the tour, which god mode doesn't stop
                # everywhere, leaves no level to save: the load after is
                # then the previous level's save)
                if re.search(r"ERROR|Error:|WARNING: .*(leak|overflow)|Segmentation|AddressSanitizer|"
                             r"You must be alive|Not playing a game|Couldn't open savegame", s):
                    events.write(s + "\n"); events.flush()

def send(cmd):
    if p.poll() is not None:
        raise SystemExit("game exited: %s" % p.returncode)
    log.write("> " + cmd + "\n")
    p.stdin.write((cmd + "\n").encode()); p.stdin.flush()
    pump(0.15)

def wait_mark(tag, t=None):
    """sends an echo and waits for it: the commands before it are done
    (lines keeps what came before it, for the caller)"""
    global nmark
    nmark += 1
    tag = "%s_%d" % (tag, nmark)
    if len(lines) > 200000:
        del lines[:100000]
    send("echo RIGMARK_" + tag)
    end = time.time() + (t or a.timeout)
    while time.time() < end:
        pump(0.5)
        # (endswith: some commands, listGuis, end without a newline)
        if any(l.strip().endswith("RIGMARK_" + tag) for l in lines):
            return True
        if p.poll() is not None:
            raise SystemExit("game exited: %s" % p.returncode)
    events.write("TIMEOUT waiting for %s\n" % tag); events.flush()
    return False

def rss():
    try:
        for l in open("/proc/%d/status" % p.pid):
            if l.startswith("VmRSS"):
                return int(l.split()[1]) // 1024
    except OSError:
        pass
    return -1

def total_after(cmd, pat):
    lines.clear(); send(cmd); wait_mark("t", 30)
    for l in reversed(lines):
        m = re.search(pat, l)
        if m:
            return m.group(1)
    return "?"

def after(cmd, t=30):
    lines.clear(); send(cmd); wait_mark("t", t)
    return list(lines)

def grab(ls, pat, n=1, default="?"):
    for l in reversed(ls):
        m = re.search(pat, l)
        if m:
            return m.groups() if n > 1 else m.group(1)
    return (default,) * n if n > 1 else default

def frame_ms(secs):
    """averages com_speeds over a few seconds: whole frame, game, renderer
    front end, back end (ms). The back end here is software GL, not a phone"""
    ls = after("com_speeds 1")
    pump(secs)
    ls = after("com_speeds 0")
    v = [tuple(int(x) for x in m.groups()) for m in
         (re.search(r"all:\s*(\d+) gfr:\s*(\d+) rf:\s*(\d+) bk:\s*(\d+)", l) for l in ls) if m]
    if not v:
        return ("?",) * 4
    v = v[len(v) // 4:] or v
    return tuple("%.1f" % (sum(x[i] for x in v) / len(v)) for i in range(4))

COLS = ("lap level point rss_mb heap_mb heapfree_mb model_mb image_mb guis gui_mb sound_kb sounds entdefs lightdefs interactions "
        "vc_active vc_free vc_kb vc_free_kb src_used src_loop emitters em_playing channels "
        "ms_all ms_game ms_front ms_back time").split()
if mem.tell() == 0:
    mem.write("\t".join(COLS) + "\n")

def sample(lap, m, where):
    imgs = grab(after("listImages"), r"([\d.]+) total megabytes")
    ls = after("printMemInfo")
    model = grab(ls, r"Used model memory:\s*([\d,]+) bytes")
    model = "%.1f" % (int(model.replace(",", "")) / 1048576.0) if model != "?" else model
    heap, heapfree = grab(ls, r"malloc in use: (\d+) kB, free in the heap: (\d+) kB", 2)
    heap = heap if heap == "?" else int(heap) // 1024
    heapfree = heapfree if heapfree == "?" else int(heapfree) // 1024
    guis, guimb = grab(after("listGuis"), r"(\d+) total Guis \(.*\), ([\d.]+) total Mbytes", 2)
    ls = after("listSounds")
    snd_kb = grab(ls, r"(\d+) kB total system memory used")
    nsnd = grab(ls, r"(\d+) total sounds")
    ents = grab(after("listRenderEntityDefs"), r"total active: (\d+)")
    lights, eint = grab(after("listRenderLightDefs"), r"(\d+) lightDefs, (\d+) interactions", 2)
    ls = after("listVertexCache")
    vca = grab(ls, r"(\d+) active static headers")
    vcf = grab(ls, r"(\d+) free static headers")
    vck, vcfk = grab(ls, r"(\d+) kB in active static buffers, (\d+) kB held", 2)
    ss = grab(after("soundStats"), r"(\d+) of \d+ sources in use \((\d+) looping\), (\d+) emitters \(\d+ alive, (\d+) playing\), (\d+) channels", 5)
    fm = frame_ms(a.speeds) if a.speeds > 0 else ("?",) * 4
    row = (lap, m, where, rss(), heap, heapfree, model, imgs, guis, guimb, snd_kb, nsnd, ents, lights, eint, vca, vcf, vck, vcfk) + tuple(ss) + tuple(fm) + (time.strftime("%H:%M:%S"),)
    mem.write("\t".join(str(x) for x in row) + "\n")
    mem.flush()
    if a.stopat == "%s:%s:%s" % (lap, m, where):
        # the game itself, also when BIN is a wrapper (heaptrack) that runs it
        subprocess.call(["pkill", "-9", "-f", "fs_savepath " + os.path.join(a.out, "save")])
        p.kill(); p.wait()
        raise SystemExit("stopped at " + a.stopat)

def tour(m, names):
    step = max(1, len(names) // max(1, a.tele))
    for n in names[::step][:a.tele]:
        send("teleport " + n)
        pump(a.dwell)

def entity_names():
    ls = after("listEntities", 60)
    names = [x.group(1) for x in (re.match(r"\s*\d+:\s+\S+\s+\S+\s+(\S+)", l) for l in ls) if x]
    return [n for n in names if not n.startswith(("player", "world"))]

def load(m):
    lines.clear(); send("map game/" + m)
    if not wait_mark("load_" + m):
        return False
    send("god"); send("notarget")
    if a.noclip:
        send("noclip")    # (stays on through the save: off, the player can fall where the tour ended)
    pump(3)
    return True

pump(20)
wait_mark("boot", 300)

if a.soak > 0:
    m = maps[0]
    load(m)
    send("notarget")    # off again: monsters wake and fight (god keeps the player alive)
    names = entity_names()
    sample(0, m, "loaded")
    send("timescale %g" % a.timescale)
    t0 = time.time()
    k = 0
    import random
    random.seed(1)
    while (time.time() - t0) * a.timescale < a.soak * 60:
        k += 1
        target = (k * a.every * 60) / a.timescale
        while time.time() - t0 < target:
            if names:
                send("teleport " + random.choice(names))
            for mon in filter(None, a.spawn.split(",")):
                send("spawn " + mon)
            pump(min(a.dwell * 5, max(0.1, target - (time.time() - t0))))
        send("timescale 1")
        sample(k, m, "%.0fmin" % (k * a.every))
        send("timescale %g" % a.timescale)
    send("timescale 1")
    send("savegame rig"); wait_mark("save")
    send("loadgame rig"); wait_mark("loadsave"); pump(3)
    sample(k, m, "reloaded")
else:
    for lap in range(1, a.laps + 1):
        for m in maps:
            if not load(m):
                continue
            sample(lap, m, "loaded")
            tour(m, entity_names())
            send("notarget")
            sample(lap, m, "toured")
            send("screenshot"); pump(1)
            for i in range(a.saveloops):
                send("savegame rig"); wait_mark("save_" + m)
                send("loadgame rig"); wait_mark("loadsave_" + m)
                pump(2)
                if i == 0 or i == a.saveloops - 1:
                    sample(lap, m, "reloaded%d" % (i + 1))
            if a.kill:
                send("kill"); pump(4)
                send("loadgame rig"); wait_mark("killload_" + m); pump(2)
                sample(lap, m, "killed")
send("quit")
pump(30)
print("exit", p.poll())
