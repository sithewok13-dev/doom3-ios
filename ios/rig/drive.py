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
        if any(l.strip() == "RIGMARK_" + tag for l in lines):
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

def sample(lap, m, where):
    imgs = total_after("listImages", r"([\d.]+) total megabytes")
    mem.write("%d\t%s\t%s\t%d\t%s\t%s\n" % (lap, m, where, rss(), imgs, time.strftime("%H:%M:%S")))
    mem.flush()

pump(20)
wait_mark("boot", 300)
for lap in range(1, a.laps + 1):
    for m in maps:
        lines.clear(); send("map game/" + m)
        if not wait_mark("load_" + m):
            continue
        send("god"); send("notarget")
        if a.noclip:
            send("noclip")
        pump(3)
        sample(lap, m, "loaded")
        lines.clear(); send("listEntities"); wait_mark("ents", 60)
        names = [x.group(1) for x in (re.match(r"\s*\d+:\s+\S+\s+\S+\s+(\S+)", l) for l in lines) if x]
        names = [n for n in names if not n.startswith(("player", "world"))]
        step = max(1, len(names) // max(1, a.tele))
        for n in names[::step][:a.tele]:
            send("teleport " + n)
            pump(a.dwell)
        send("notarget")   # (noclip stays on through the save: off, the player can fall where the tour ended)
        sample(lap, m, "toured")
        send("screenshot"); pump(1)
        send("savegame rig"); wait_mark("save_" + m)
        send("loadgame rig"); wait_mark("loadsave_" + m)
        pump(3)
        sample(lap, m, "reloaded")
send("quit")
pump(30)
print("exit", p.poll())
