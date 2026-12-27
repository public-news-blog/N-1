import argparse, os, sys, traceback
from brain.memory import Memory
from brain.cortex import Cortex, write_summary
from brain.util import log
from brain import config, upgrades

def out(k, v):
    p = os.getenv("GITHUB_OUTPUT")
    if p:
        with open(p, "a") as f:
            f.write(f"{k}={v}\n")

def main():
    upgrades.install()          # local AI pictures + linked sources
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "run"])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--posts", type=int, default=1)
    ap.add_argument("--skip-gate", action="store_true")
    a = ap.parse_args()
    try:
        a.force = a.force or config.manual_run()
        mem = Memory.load()
        brain = Cortex(mem, dry=a.dry_run)
        if a.cmd == "plan":
            d = brain.plan(force=a.force)
            out("publish", "true" if d.publish else "false")
        else:
            n = brain.run(posts=max(1, min(a.posts, 5)), force=a.force, skip_gate=True)
            log(f"run finished: {n} post(s) published")
            if not a.dry_run:
                mem.save()
            if n == 0 and not a.dry_run:
                write_summary()
                sys.exit(3)      # tells the workflow to retry with the next-best story
    except Exception:
        log("UNEXPECTED ERROR (swallowed so the brain never dies):")
        log(traceback.format_exc()[-1500:])
        if a.cmd == "plan":
            out("publish", "false")
    write_summary()
    sys.exit(0)

if __name__ == "__main__":
    main()
