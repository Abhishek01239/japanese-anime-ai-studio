"""The workflow agent team and the orchestrator that runs it.

Roles match docs/AGENT_ARCHITECTURE.md:

    0 Orchestrator      runs the team, keeps the board, decides pass/fail
    2 Story writer      Groq drafts a 60 s five-act story (or a built-in template)
    2 Story critic      validates; with Groq, reviews comedy and continuity and asks for revisions
    1 Animation         motion QA: joints never jump, held props never teleport, nobody freezes
    3 Scene & camera    the focus character stays in frame, captions stay inside safe zones
    4 Audio             every sound event resolves to a licensed file or the procedural fallback
    5 Rendering         parallel render, mix, mux
    7 QA                ffprobe validation, loudness, contact sheet
    8 Integration       metadata and the final hand-off

Agents 1, 3 and 4 check the compiled scene at the same time (threads), while the
writer and critic work in turn. Everything but the Groq calls is deterministic.
"""
from __future__ import annotations

import json
import math
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agents.board import Board
from agents.llm import LLM, brief

WRITER_SYS = ("You are the story writer of a stickman comedy YouTube Shorts studio. "
              "Write original, clean, all-ages physical comedy that is easy to animate with stick "
              "figures and a few props. Reply with JSON only.")
CRITIC_SYS = ("You are the story critic of a stickman comedy YouTube Shorts studio. Judge a story "
              "for: a hook in the first 3 seconds, a clear escalation, a twist, a big climax and a "
              "loopable ending; actions that stick figures can perform; props used continuously "
              "(picked up before held, never appearing from nowhere); short punchy captions. "
              'Reply with JSON: {"approved": true|false, "score": 0-10, "notes": ["..."]}.')


# --------------------------------------------------------------------------- story
def write_story(task, llm: LLM, idea: str, rng: random.Random, template_name: str | None):
    from shorts.skit import IDEAS, SCHEMA_HINT
    from shorts.stories import template
    if template_name:
        task.report["source"] = f"template:{template_name}"
        return template(template_name)
    idea = idea or rng.choice(IDEAS)
    task.report["idea"] = idea[:80]
    draft = llm.json(WRITER_SYS + "\n\n" + brief("story-timeline-engineer"),
                     f"Write a funny, original 60-second stickman comedy story about: {idea}.\n{SCHEMA_HINT}",
                     temperature=0.9)
    if draft is None:
        from shorts.stories import BY_NAME
        name = rng.choice(sorted(BY_NAME))                   # valid fallback, varied per seed
        task.report.pop("idea", None)
        task.report["source"] = f"template:{name} (Groq unavailable)"
        return template(name)
    task.report["source"] = "groq"
    return draft            # raw: the critic judges what the writer really wrote


def critique(task, llm: LLM, story: dict, mode: str, rounds: int = 2, fallback: bool = True):
    """Schema + semantic validation and comic pacing, then (with Groq) a review; the
    writer revises up to `rounds` times. An invalid generated story is replaced by a
    built-in one; an invalid story file (fallback=False) stops the run."""
    import copy
    from shorts.skit import SCHEMA_HINT, _clean
    from shorts.stories import template
    from shorts.story_schema import check_story
    from shorts.timeline import TimelineError, _f, compile_story, pacing_report

    def hard_problems(s):
        p = check_story(s)
        total = sum(_f(b.get("seconds"), 0.0) or 0.0 for b in s.get("beats") or [] if isinstance(b, dict))
        if not 35 <= total <= 75:
            p.append(f"length {total:.0f}s is outside 35-75 s (it is fitted to 55-60 s later)")
        return p

    def pacing(s):
        try:
            return pacing_report(compile_story(copy.deepcopy(_clean(s)), 30, mode="preview"))["warnings"]
        except Exception:  # noqa: BLE001 - pacing is advice only
            return []

    history = []
    for r in range(rounds + 1):
        problems = hard_problems(story)
        advice = pacing(story) if not problems else []
        review = None
        if llm.available:
            review = llm.json(CRITIC_SYS, json.dumps({"story": story, "validator_problems": problems,
                                                      "pacing_advice": advice})[:20000], temperature=0.2)
        notes = list(problems) + advice + list((review or {}).get("notes", []))[:6]
        approved = not problems and (review is None or bool(review.get("approved", True))
                                     or float(review.get("score", 0) or 0) >= 7)
        history.append({"round": r, "problems": len(problems), "score": (review or {}).get("score"),
                        "approved": approved})
        if approved or not llm.available or r == rounds:
            break
        revised = llm.json(WRITER_SYS, "Revise this story. Fix every note and keep what works.\n"
                           f"NOTES: {json.dumps(notes)}\nSTORY: {json.dumps(story)}\n{SCHEMA_HINT}",
                           temperature=0.6)
        if revised is None:
            break
        story = revised
    task.report["rounds"] = len(history)
    task.report["review"] = history[-1]
    problems = hard_problems(story)
    if problems:
        if not fallback:
            task.problems.extend(problems[:8])
            raise TimelineError(problems)
        task.report["fallback"] = f"invalid after review ({problems[0][:60]}): used the built-in story"
        story = template("last_slice")
    else:
        advice = pacing(story)
        if advice:
            task.report["pacing"] = "; ".join(advice)[:120]
    return story


# --------------------------------------------------------------------------- checks
def animation_check(task, short, fps: int = 30):
    """Agent 1: joints never jump between frames, props never teleport, nobody freezes."""
    frames = int(short.duration * fps)
    prev_j, still, worst_j = {}, {}, {}
    flights = {p.id: [(e.t - 0.05, e.t + e.dur + 0.05) for e in p.events if e.kind == "detach"]
               for p in short.world}
    prev_p, worst_p = {}, {}
    keys = ("l_wrist", "r_wrist", "l_ankle", "r_ankle", "head")
    for i in range(frames):
        t = i / fps
        poses = short.poses(t)
        for nm, (pose, x) in poses.items():
            j = short.chars[nm].solve(pose)
            pts = [(j[k][0] * short.scale[nm], j[k][1] * short.scale[nm]) for k in keys]
            if nm in prev_j:
                jump = max(math.dist(a, b) for a, b in zip(pts, prev_j[nm]))
                if jump > worst_j.get(nm, (0, 0))[0]:
                    worst_j[nm] = (jump, t)
            sig = (round(pose.breath, 3), round(pose.head, 2), round(pose.eye_x, 2), round(pose.blink, 2),
                   round(x, 1), round(pose.l_arm, 1))
            still[nm] = still.get(nm, 0) + 1 if sig == still.get(nm + "_sig") else 0
            still[nm + "_sig"] = sig
            if still[nm] >= 6:
                task.problems.append(f"{nm} frozen around {t:.2f}s")
                still[nm] = -10_000
            prev_j[nm] = pts
        for p in short.world:
            st = short.world.state(p.id, t, short.hand)
            if not st.visible or any(a <= t <= b for a, b in flights[p.id]):
                prev_p.pop(p.id, None)
                continue
            if p.id in prev_p:
                d = math.dist(prev_p[p.id], (st.x, st.y))
                if d > worst_p.get(p.id, (0, 0))[0]:
                    worst_p[p.id] = (d, t)
            prev_p[p.id] = (st.x, st.y)
    for nm, (d, t) in worst_j.items():
        if d > 300:
            task.problems.append(f"{nm}: a joint jumps {d:.0f}px at {t:.2f}s")
    for pid, (d, t) in worst_p.items():
        if d > 160:
            task.problems.append(f"prop {pid} jumps {d:.0f}px at {t:.2f}s")
    task.report["max joint step px"] = round(max((d for d, _ in worst_j.values()), default=0))
    task.report["max prop step px"] = round(max((d for d, _ in worst_p.values()), default=0))


def scene_check(task, short, fps: int = 10):
    """Agent 3: the shot's focus character is in frame; captions stay in the safe zones;
    the spatial layout audit (spacing, feet on the floor, furniture, face cuts) passes."""
    from shorts.captions import BOTTOM_SAFE, TOP_SAFE
    from shorts.spatial import audit
    out, total = 0, 0
    for i in range(int(short.duration * fps)):
        t = i / fps
        si = next((k for k, s in enumerate(short.tl.shots) if s.start <= t < s.end), None)
        shot = short.tl.shots[si] if si is not None else None
        if not shot or shot.focus not in short.performers:
            continue
        settle = short.camera.transition_dur(si)
        if shot.kind in ("punch", "reaction"):
            settle = max(settle, 0.2)
        if t - shot.start < settle:
            continue                                   # camera still moving to the new framing
        x = short.performers[shot.focus].x_at(t)
        if short.stage.is_offscreen(x):
            continue                                   # walked off on purpose
        cx, _, zoom, sx, _ = short.camera.at(t)
        screen_x = (x - cx) * zoom + 540 + sx
        total += 1
        if not 0 <= screen_x <= 1080:
            out += 1
    frac = out / max(1, total)
    task.report["focus out of frame"] = f"{100 * frac:.1f}%"
    if frac > 0.03:
        task.problems.append(f"focus character out of frame in {100 * frac:.1f}% of sampled frames")
    for c in short.tl.captions:
        if c.end - c.start < 0.6:
            task.problems.append(f"caption '{c.text[:20]}' shows for only {c.end - c.start:.2f}s")
    task.report["captions"] = len(short.tl.captions)
    task.report["safe zone"] = f"top {TOP_SAFE}, bottom {BOTTOM_SAFE}"
    lay = audit(short, fps=fps)
    task.report["layout"] = (f"min gap {lay.min_separation:.0f}px, furniture overlap "
                             f"{len(lay.furniture_overlaps)} frames, face cuts {len(lay.face_cut)}")
    task.problems.extend(lay.problems())


def audio_check(task, short):
    """Agent 4: the SFX library validates, every sound event resolves (file, approved
    download or procedural fallback), and the automatic cues are reported."""
    from audio.sfx_library import SfxLibrary
    lib = SfxLibrary()
    rep = lib.validate()
    task.problems.extend(f"sfx library: {p}" for p in rep["problems"])
    task.report["auto cues"] = len(short.cue_sheet.entries) if getattr(short, "cue_sheet", None) else 0
    origins = {}
    for ev in short.tl.sounds:
        try:
            origins[lib.resolve(ev.name).origin] = origins.get(lib.resolve(ev.name).origin, 0) + 1
        except Exception as e:  # noqa: BLE001
            task.problems.append(f"sound {ev.name}: {e}")
    task.report["sound events"] = len(short.tl.sounds)
    task.report["origins"] = origins
    task.report["music beds"] = len((short.tl.music or {}).get("beds") or ([short.tl.music] if short.tl.music else []))


# --------------------------------------------------------------------------- QA
def contact_sheet(video: Path, out: Path, duration: float, n: int = 12) -> Path | None:
    times = [duration * (i + 0.5) / n for i in range(n)]
    sel = "+".join(f"eq(n\\,{int(t * 15)})" for t in times)
    sheet = out / "contact_sheet.png"
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(video), "-vf",
                        f"fps=15,select='{sel}',scale=180:-1,tile=6x2", "-frames:v", "1", str(sheet)],
                       capture_output=True, text=True)
    return sheet if r.returncode == 0 and sheet.exists() else None


# --------------------------------------------------------------------------- orchestrator
def run_team(out: Path, mode: str = "preview", template_name: str | None = None, idea: str = "",
             story_file: str | None = None, workers: int | None = None, seed: int | None = None,
             strict: bool = False, voices: bool = False, log=print, style: str = "stick") -> int:
    from shorts.director import Short
    from shorts.render import MODES
    from shorts.validate import check

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    board, llm, rng = Board(out, log), LLM(log=log), random.Random(seed)
    log(f"[orchestrator] mode={mode}, Groq={'on' if llm.available else 'off (deterministic agents only)'}")

    if story_file:
        story = json.loads(Path(story_file).read_text(encoding="utf-8"))
        board.run(board.task("2 Story writer", "load story file"),
                  lambda t: t.report.update(source=story_file))
    else:
        story = board.run(board.task("2 Story writer", "write the story"),
                          lambda t: write_story(t, llm, idea, rng, template_name))
    from shorts.timeline import TimelineError
    try:
        story = board.run(board.task("2 Story critic", "validate and review the story"),
                          lambda t: critique(t, llm, story, mode, rounds=2 if llm.available else 0,
                                             fallback=not story_file))
    except TimelineError as e:
        log("[orchestrator] the story file is invalid:\n  - " + "\n  - ".join(e.problems))
        board.publish_summary()
        return 1

    m = MODES[mode]
    settings = None
    if voices:
        from config.settings import load_settings
        settings = load_settings()
    short = board.run(board.task("8 Integration", "compile timeline, choreography, camera"),
                      lambda t: Short(story, settings, out / "work", width=m["width"], height=m["height"],
                                      fps=m["fps"], voices=voices, mode=mode, log=log, style=style))
    (out / "story.json").write_text(json.dumps(short.skit, indent=2, ensure_ascii=False), encoding="utf-8")

    checks = [("1 Animation", "motion QA (joints, props, idle)", lambda t: animation_check(t, short)),
              ("3 Scene & camera", "framing and caption QA", lambda t: scene_check(t, short)),
              ("4 Audio", "resolve every sound event", lambda t: audio_check(t, short))]
    tasks = [(board.task(a, title), fn) for a, title, fn in checks]
    with ThreadPoolExecutor(len(tasks)) as pool:            # these three work in parallel
        for f in [pool.submit(board.run, tk, fn) for tk, fn in tasks]:
            f.result()

    video = board.run(board.task("5 Rendering", f"render {short.frames} frames"),
                      lambda t: short.render(out / "youtube_short.mp4", workers=workers, log=log))

    def qa(t):
        rep = check(video, m["width"], m["height"], m["fps"], frames=short.frames,
                    min_seconds=55 if mode == "production" else None,
                    max_seconds=60 if mode == "production" else None, loudness=True)
        (out / "validation.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
        t.report.update(frames=rep.get("frames"), duration=rep.get("duration"),
                        lufs=(rep.get("loudness") or {}).get("integrated"))
        t.problems.extend(rep["problems"])
        if not rep["ok"]:
            t.status = "FAILED"
        sheet = contact_sheet(video, out, short.duration)
        t.report["contact sheet"] = sheet.name if sheet else "not made"
        return rep
    rep = board.run(board.task("7 QA", "ffprobe validation, loudness, contact sheet"), qa)

    board.run(board.task("0 Orchestrator", "final acceptance"),
              lambda t: t.report.update(groq_calls=llm.calls,
                                        blocked=[x.agent for x in board.tasks if x.status == "BLOCKED"]))
    board.publish_summary()
    log(board.markdown())
    if not rep["ok"]:
        return 1
    if strict and any(t.status != "COMPLETED" for t in board.tasks):
        return 1
    return 0
