"""Turn a story into a finished vertical Short (1080x1920 MP4 with sound).

The director wires the engine together:

    story ─ skit._clean ─ timeline.compile_story (timing, events, validation)
          ─ choreo (performers with IK, prop interactions, automatic cues)
          ─ camera.CameraPath (pre-computed shots, transitions, shakes)
    frame(t) ─ scene_graph.SceneGraph: set · decor · props · characters · VFX · captions · overlays
    render() ─ shorts.render (parallel frame batches) + audio.shorts_mixer

All drawing happens in a logical 1080x1920 frame; other output sizes (the
540x960 preview) scale the canvas, so a preview frames exactly like the
production render.

Styles (C6): `style="stick"` (default) is the stick-figure engine, unchanged.
`style="cartoon"` draws every cast member that has a package in
`assets/cartoon/<name lower>` as a `CartoonCharacter` (C2-C5: puppet, faces,
lip-sync, acting, secondary motion, smears), driven by an `ActingPerformer`
built from the choreographer's beats; anyone without a package stays a stick
figure. Cartoon figures get a `DrawContext` (pose history, the line they are
speaking as a `LipSyncTrack`, a stable seed) and hold props on their hand
art's grip point.
"""
from __future__ import annotations

import hashlib
import math
import random
from pathlib import Path

import numpy as np
import skia

from animation.easing import ease_in_out_cubic
from animation.rig2d.design import Design
from animation.rig2d.rig import vec, add
from animation.rig2d.stage import voice_envelope
from animation.rig2d.stick import StickFigure
from shorts.camera import CameraKey, CameraPath, ShakeTrigger
from shorts.captions import BubbleRenderer, CaptionRenderer, caption_typeface, TOP_SAFE
from shorts.choreo import Choreographer
from shorts.decor import Decor
from shorts.effects import Effects, SCREEN_KINDS, effect_layer
from shorts.layers import DEPTH_LAYER, Layer, Stage
from shorts.scene_graph import SceneGraph, View
from shorts.sets import FLOOR_LINE, paint_set
from shorts.timeline import compile_story

LW, LH = 1080, 1920
FONT = "DejaVu Sans"
STYLES = ("stick", "cartoon")
CARTOON_ROOT = Path(__file__).resolve().parents[1] / "assets" / "cartoon"


def _seed(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)


def P(c, a=255):
    return skia.Paint(AntiAlias=True, Color=skia.Color(int(c[0]), int(c[1]), int(c[2]), int(a)))


class Short:
    def __init__(self, skit: dict, settings=None, work_dir: str | Path = ".",
                 width: int = 1080, height: int = 1920, fps: int = 30, voices: bool = True,
                 mode: str = "production", duration_range: tuple | None = None, log=print,
                 camera_keys: list | None = None, auto_cues: bool = True, style: str = "stick"):
        from shorts.skit import _clean
        if style not in STYLES:
            raise ValueError(f"style must be one of {STYLES}, not {style!r}")
        self.style = style
        self.skit = _clean(skit)
        self.s, self.log = settings, log
        self.W, self.H, self.fps, self.mode = width, height, fps, mode
        self.k = width / LW
        self.work = Path(work_dir)
        self.work.mkdir(parents=True, exist_ok=True)
        self.seed = _seed(self.skit["title"])
        self.tf = skia.Typeface(FONT, skia.FontStyle.Bold())
        self.names = [c["name"] for c in self.skit["characters"]]
        self.chars = {c["name"]: self._figure(c) for c in self.skit["characters"]}
        self.cartoon = {n for n, ch in self.chars.items() if not isinstance(ch, StickFigure)}
        self.depth = {c["name"]: c.get("depth", "main") for c in self.skit["characters"]}
        self.BW, self.BH = int(LW * 1.9), int(LH * 1.1)
        self.ground = self.BH * FLOOR_LINE + (self.BH * (1 - FLOOR_LINE)) * 0.3
        base_h = (0.47 if len(self.names) < 3 else 0.42) * LH
        self.scale = {n: base_h * (1.0 + 0.05 * ((_seed(n) % 5) - 2) / 2) / self.chars[n].standing_height
                      for n in self.names}
        body_w = max(2 * ch.head_r * self.scale[n] for n, ch in self.chars.items())
        self.stage = Stage(self.BW, self.BH, LW, LH, self.ground, body_w)
        lines = self._voice_lines() if voices else {}
        if not lines:
            lines = self._silent_lines()
        self.tl = compile_story(self.skit, fps, lines, mode, duration_range)
        self.duration = self.tl.duration
        self.frames = self.tl.frames
        env_lines = [{"wav": ln.wav, "start": ln.start, "end": ln.end} for ln in self.tl.lines]
        self.envelope = voice_envelope(env_lines, self.duration, fps)
        self._flap_silent_lines()
        ch = Choreographer(self.skit, self.tl, self.stage, self.chars, self.scale, self.envelope,
                           fps, _seed)
        self.performers = ch.run()
        self._pose_cache: dict = {}
        self._ctx_cache: dict = {}
        self.speech = []
        self.world = ch.world
        self.hand_props = ch.hand_props
        if self.cartoon:
            self._cartoon_setup()
        self.tl.sounds = sorted(self.tl.sounds + ch.cues.sounds, key=lambda s: s.t)
        self.tl.vfx = self.tl.vfx + ch.cues.vfx
        self.camera = CameraPath(self.tl, self.stage, self._char_box, self._positions, self.seed)
        self.camera.shakes = ch.cues.shakes
        self.cue_sheet = None
        if auto_cues:                       # timeline-driven sounds (audio/cues.py)
            from audio.cues import SHAKE_ON, build_cues
            self.cue_sheet = build_cues(self.tl, self.performers, self.world, self.stage,
                                        self.duration)
            self.tl.sounds = sorted(self.tl.sounds + self.cue_sheet.events(), key=lambda s: s.t)
            self.camera.shakes = self.camera.shakes + [
                ShakeTrigger(e.t, SHAKE_ON[e.name]) for e in self.cue_sheet.entries if e.name in SHAKE_ON]
        self.camera.extent = self._extent
        self.camera.head = self._head
        self.camera.keys = [k if isinstance(k, CameraKey) else CameraKey(**k) for k in (camera_keys or [])]
        self.camera.build()
        self.set_img = paint_set(self.skit["location"], self.BW, self.BH, self.seed)
        self.decor = Decor(self.skit["location"], self.BW, self.BH, self.seed)
        self.effects = Effects(self.tf)
        self.captions = CaptionRenderer(caption_typeface())
        self.bubbles = BubbleRenderer(self.tf)

    # -- voices --------------------------------------------------------------------
    def _voice_lines(self) -> dict:
        """{(beat, who): {wav, seconds, text}} for every line with `say` (Kokoro/Piper)."""
        out = {}
        if self.s is None:
            return out
        try:
            from audio.tts_engine import TTSEngine, wav_duration
            from audio.voice_manager import assign_voice
            tts = TTSEngine(self.s.piper_voice_dir, provider=self.s.tts_provider,
                            kokoro_model_dir=getattr(self.s, "kokoro_model_dir", "models/kokoro"))
        except Exception as e:  # noqa: BLE001 - voices are optional
            self.log(f"[shorts] no TTS ({e}); lines shown as bubbles only")
            return out
        for bi, beat in enumerate(self.skit["beats"]):
            for a in beat["actions"]:
                if not a["say"]:
                    continue
                look = next((c.get("look", "") for c in self.skit["characters"]
                             if c["name"] == a["who"]), "")
                profile = {"name": a["who"], "slug": a["who"].lower(),
                           "age": 16,          # cartoon cast: the lively young voices
                           "gender_presentation": "female" if any(
                               k in look for k in ("long hair", "bow")) else "male"}
                wav = self.work / f"line{bi}_{a['who']}.wav"
                try:
                    if self.style == "cartoon":   # Kokoro phoneme timings for lip-sync (C3)
                        from audio.phoneme_timing import synthesize_line
                        synthesize_line(tts, a["say"], wav, assign_voice(profile), a["emotion"])
                    else:
                        tts.synthesize(a["say"], wav, assign_voice(profile), emotion=a["emotion"])
                    out[(bi, a["who"])] = {"wav": str(wav), "seconds": wav_duration(wav),
                                           "text": a["say"]}
                except Exception as e:  # noqa: BLE001
                    self.log(f"[shorts] voice failed for {a['who']}: {e}")
        return out

    def _silent_lines(self) -> dict:
        """Lines without a voice still get timing (for bubbles and mouth flaps)."""
        out = {}
        for bi, beat in enumerate(self.skit["beats"]):
            for a in beat["actions"]:
                if a["say"]:
                    out[(bi, a["who"])] = {"wav": "", "text": a["say"],
                                           "seconds": min(beat["seconds"] - 0.6,
                                                          0.4 + 0.3 * len(a["say"].split()))}
        return out

    def _flap_silent_lines(self):
        env = self.envelope
        for ln in self.tl.lines:
            if ln.wav:
                continue
            for i in range(int(ln.start * self.fps), min(len(env), int(ln.end * self.fps))):
                u = i / self.fps - ln.start
                env[i] = max(env[i], 0.25 + 0.6 * abs(math.sin(u * math.pi * 4.2)))

    # -- world geometry --------------------------------------------------------------
    def _positions(self, t: float) -> dict:
        return {nm: p.x_at(t) for nm, p in self.performers.items()}

    def _char_box(self, nm, x):
        h = self.chars[nm].standing_height * self.scale[nm]
        return x, self.ground - h, h

    EXTENT_BLEND = 0.4         # s: framing widths change smoothly at beat boundaries

    def _extent(self, nm: str, t: float) -> tuple[float, float]:
        """Half-widths (left, right) of a figure for framing: wider when lying or crouching.
        Eased over EXTENT_BLEND from the previous beat's widths, so a wide shot's zoom never
        jumps when an action starts (the camera frames from these)."""
        perf = self.performers[nm]
        i = perf.beat_at(t)
        e = self._beat_extent(nm, perf.beats[i], t)
        u = (t - perf.beats[i].start) / self.EXTENT_BLEND
        if i > 0 and u < 1.0:
            p = self._beat_extent(nm, perf.beats[i - 1], t)
            w = ease_in_out_cubic(max(0.0, u))
            e = (p[0] + (e[0] - p[0]) * w, p[1] + (e[1] - p[1]) * w)
        return e

    def _beat_extent(self, nm: str, b, t: float) -> tuple[float, float]:
        half = self.stage.body_w / 2
        if b.action in ("fall", "recover"):
            k = 0.45 if b.action == "fall" else 0.45 * max(0.0, 1 - (t - b.start) / 0.8)
            reach = max(half, self.chars[nm].standing_height * self.scale[nm] * k)
            fd = 1 if b.facing >= 0 else -1
            return (reach, half) if fd > 0 else (half, reach)
        if b.action in ("grab", "reach") and b.target is not None and b.target[1] > 60:
            return half * 1.6, half * 1.6
        return half, half

    def _head(self, nm: str, t: float) -> tuple[float, float, float]:
        """(x, y, radius) of a figure's head in world pixels (camera face protection)."""
        hx, hy, r, _ = self.anchor(nm, t, "head")
        return hx, hy, r

    def _speaker(self, t):
        return next((ln.who for ln in self.tl.lines if ln.start <= t < ln.end), None)

    def poses(self, t: float) -> dict:
        """{name: (pose, x)} at time t, looking at whoever speaks (cached per time)."""
        key = round(t, 6)
        if key in self._pose_cache:
            return self._pose_cache[key]
        speaker = self._speaker(t)
        sx = self.performers[speaker].x_at(t) if speaker else None
        out = {nm: p.pose(t, speaker_x=sx if nm != speaker else None)
               for nm, p in self.performers.items()}
        if len(self._pose_cache) > 8:
            self._pose_cache.clear()
        self._pose_cache[key] = out
        return out

    def to_world(self, nm: str, x: float, t: float, pt) -> tuple[float, float]:
        """A point in a figure's local units → world pixels (with squash and stretch)."""
        ch, sc = self.chars[nm], self.scale[nm]
        s = self.performers[nm].squash_at(t)
        off = ch.thigh + ch.shin + 12
        return x + sc * pt[0] / math.sqrt(s), self.ground + sc * s * (pt[1] - off)

    def hand(self, nm: str, side: str, t: float):
        """World position of a figure's fist (where a held prop sits) and its facing (±1)."""
        pose, x = self.poses(t)[nm]
        j = self.chars[nm].solve(pose)
        if nm in self.cartoon:                # the hand art's grip point (C5 props bridge)
            from animation.cartoon.props_bridge import grip_point
            grip = grip_point(self.chars[nm], j, side, pose, self.draw_context(nm, t))
        else:
            grip = add(j[f"{side}_wrist"], vec(j[f"{side}_fore_a"], 8))
        wx, wy = self.to_world(nm, x, t, grip)
        return wx, wy, 1 if pose.turn >= 0 else -1

    def anchor(self, nm: str, t: float, where: str):
        """(x, y, unit radius, facing) of a VFX anchor on a figure."""
        pose, x = self.poses(t)[nm]
        ch, sc = self.chars[nm], self.scale[nm]
        j = ch.solve(pose)
        r = ch.head_r * sc
        fd = 1 if pose.turn >= 0 else -1
        if where == "feet":
            return x, self.ground, r, fd
        if where == "hand":
            side = "l" if fd > 0 else "r"
            hx, hy, _ = self.hand(nm, side, t)
            return hx, hy, r * 0.6, fd
        hx, hy = self.to_world(nm, x, t, j["head"])
        if where == "mouth" and nm in self.cartoon:
            mx, my = self.to_world(nm, x, t, ch.anchor("mouth", j, pose, self.draw_context(nm, t)))
            return mx, my, r * 0.7, fd
        if where == "mouth":
            return hx + fd * r * 0.5, hy + r * 0.35, r * 0.7, fd
        if where == "body":
            bx, by = self.to_world(nm, x, t, j["pelvis"])
            return bx, by - r, r, fd
        return hx, hy, r, fd

    # -- drawing helpers ---------------------------------------------------------
    def _draw_char(self, c, nm, pose, x, t):
        ch, sc = self.chars[nm], self.scale[nm]
        s = self.performers[nm].squash_at(t)
        c.save()
        c.translate(x, self.ground)
        c.scale(sc / math.sqrt(s), sc * s)
        c.translate(0, -(ch.thigh + ch.shin + 12))
        if nm in self.cartoon:
            ch.draw(c, pose, self.draw_context(nm, t))
        else:
            ch.draw(c, pose)
        c.restore()

    def _character(self, c, nm, t, pose, x):
        ch, sc = self.chars[nm], self.scale[nm]
        perf = self.performers[nm]
        cur = perf.beats[perf.beat_at(t)]
        ch.props = {}
        legacy = next((p for s, e, p in self.hand_props[nm] if s <= t < e), "")
        if legacy:
            ch.props = {"l" if pose.turn > 0.05 else "r": legacy}
        ch.hair_up = 1.0 if pose.emotion == "hyper" or cur.action == "shock" else 0.0
        ch.mug_tilt = 0.0
        if cur.action == "drink":
            from animation.rig2d.actions import ease
            ch.mug_tilt = -(1 if pose.turn >= 0 else -1) * 45 * ease((t - cur.start - 0.3) / 0.5)
        lying = cur.action == "fall" and t - cur.start > 0.4
        shadow = 120 * sc * (1 - min(0.5, pose.lift / 400)) * (1.5 if lying else 1.0)
        sp = P((50, 35, 25), int(70 * (1 - min(0.6, pose.lift / 300))))
        sp.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 10))
        c.drawOval(skia.Rect(x - shadow, self.ground - 16, x + shadow, self.ground + 16), sp)
        ch.boil = int(t * 8) + 1 + (_seed(nm) % 97)
        prev_x = perf.x_at(max(0.0, t - 0.12))
        vx = (x - prev_x) / 0.12 / max(1e-6, sc)
        ch.hair_swing = max(-1.0, min(1.0, -vx / 1600))
        if cur.action == "run" and nm not in self.cartoon:   # stick motion smear: one ghost
            gp, gx = perf.pose(max(0.0, t - 1 / self.fps))
            c.saveLayer(None, skia.Paint(Alpha=55))
            self._draw_char(c, nm, gp, gx, t)
            c.restore()
        self._draw_char(c, nm, pose, x, t)

    # -- cartoon style (C6) ------------------------------------------------------------
    def _figure(self, c: dict):
        """The drawable for a cast member: a cartoon puppet when the style asks for it
        and a package exists, else the stick figure."""
        if self.style == "cartoon":
            pkg = CARTOON_ROOT / (c.get("asset") or c["name"]).lower()
            if (pkg / "character.json").exists():
                from animation.cartoon.assets import load_character
                from animation.cartoon.puppet import CartoonCharacter
                return CartoonCharacter(load_character(pkg))
            self.log(f"[cartoon] no package for {c['name']}; stick figure")
        return StickFigure(Design(name=c["name"]), look=c.get("look", ""))

    def _cartoon_setup(self):
        """Acting performers (same beats, C5 acting and pose springs) and the speech
        tracks for lip-sync, built once."""
        from dataclasses import fields
        from animation.cartoon import lipsync as L
        from animation.cartoon.acting import ActingPerformer
        from animation.rig2d.actions import Performer
        for nm in self.cartoon:
            p = self.performers[nm]
            kw = {f.name: getattr(p, f.name) for f in fields(Performer)}
            self.performers[nm] = ActingPerformer(**kw, rig=self.chars[nm],
                                                  grips=lambda t, nm=nm: self._grip_sides(nm, t))
        for ln in self.tl.lines:              # voiced lines; a silent line keeps the mouth flaps
            if ln.who in self.cartoon and ln.wav and Path(ln.wav).exists():
                self.speech.append(L.load_track(ln.who, ln.start, ln.end, ln.wav, self._line_text(ln)))
        n_real = sum(1 for tr in self.speech if tr.timings)
        self.log(f"[cartoon] {len(self.cartoon)} cartoon figure(s): {sorted(self.cartoon)}; "
                 f"{len(self.speech)} speech track(s), {n_real} with phoneme timings")

    def _grip_sides(self, nm: str, t: float) -> set:
        """Hands of `nm` holding a prop at t, from the prop events alone (no poses: the
        performer asks this while it is building a pose)."""
        sides = set()
        for p in self.world:
            side = None
            for ev in p.events:
                if ev.t > t:
                    break
                if ev.kind == "attach":
                    side = ev.side if ev.who == nm else None
                elif ev.kind in ("detach", "consume"):
                    side = None
            if side:
                sides.add(side)
        legacy = next((pr for s, e, pr in self.hand_props.get(nm, []) if s <= t < e), "")
        if legacy:
            pose_turn = self.performers[nm].beats[self.performers[nm].beat_at(t)].facing
            sides.add("l" if pose_turn > 0.05 else "r")
        return sides

    def speech_at(self, nm: str, t: float):
        """The `LipSyncTrack` of the line `nm` is speaking at t, or None."""
        best = None
        for tr in self.speech:
            if tr.who == nm and tr.start <= t < tr.end and (best is None or tr.start > best.start):
                best = tr
        return best

    def draw_context(self, nm: str, t: float):
        """The DrawContext of a cartoon figure at t (one per figure and frame)."""
        key = (nm, round(t, 6))
        c = self._ctx_cache.get(key)
        if c is None:
            from animation.cartoon.interfaces import DrawContext
            perf, sc = self.performers[nm], self.scale[nm]

            def pose_at(q, perf=perf):
                q = max(0.0, q)
                spk = self._speaker(q)
                sx = self.performers[spk].x_at(q) if spk and spk != nm else None
                return perf.pose(q, speaker_x=sx)[0]
            if len(self._ctx_cache) > 16:
                self._ctx_cache.clear()
            c = DrawContext(t, self.fps, nm, pose_at, speech=self.speech_at(nm, t),
                            seed=_seed(nm) % 9973,
                            extras={"x_at": lambda q, perf=perf, sc=sc: perf.x_at(max(0.0, q)) / sc})
            self._ctx_cache[key] = c
        return c

    def _vignette(self, c):
        if not hasattr(self, "_vig"):
            g = skia.GradientShader.MakeRadial(
                (LW / 2, LH * 0.48), LH * 0.72,
                [skia.Color(0, 0, 0, 0), skia.Color(0, 0, 0, 0), skia.Color(40, 20, 10, 70)],
                [0.0, 0.62, 1.0])
            self._vig = skia.Paint(Shader=g)
        c.drawRect(skia.Rect(0, 0, LW, LH), self._vig)

    # -- frames ----------------------------------------------------------------------
    def view(self, t: float) -> View:
        cx, cy, zoom, shx, shy = self.camera.at(t)
        return View(cx, cy, zoom, shx, shy, LW, LH)

    def build_graph(self, t: float) -> tuple[SceneGraph, View]:
        """The scene graph of frame t (every draw call as a node, in strict layer order)."""
        t = min(t, self.duration - 1e-6)
        view = self.view(t)
        cx, cy, zoom = view.cx, view.cy, view.zoom
        poses = self.poses(t)
        xs = {nm: x for nm, (_, x) in poses.items()}
        shot = self.tl.shots[max(0, max((i for i, s in enumerate(self.tl.shots) if s.start <= t),
                                        default=0))]
        focus = shot.focus
        g = SceneGraph()
        g.node("set", Layer.BACKGROUND, lambda cv: cv.drawImage(self.set_img, 0, 0))
        for k, item in enumerate(self.decor.items):
            g.node(f"decor:{item.kind}", Layer.BG_DECOR,
                   lambda cv, item=item: self.decor.draw(cv, item, t), z=k)
        held_by = {}
        for p in self.world:
            st = self.world.state(p.id, t, self.hand)
            if st.held:
                held_by.setdefault(st.owner, []).append(p.id)
                continue
            z = p.spec.z + (0.5 if p.parent and not p.inside else 0.0) + (0.25 if p.parent else 0.0)
            g.node(f"prop:{p.id}", Layer.FURNITURE,
                   lambda cv, pid=p.id: self.world.draw(cv, pid, t, self.hand), z=z)
        for nm in self.names:
            pose, x = poses[nm]
            layer = DEPTH_LAYER.get(self.depth.get(nm, "main"), Layer.MAIN)
            z = (1 if nm == focus else 0) + x / 1e5
            g.node(f"char:{nm}", layer,
                   lambda cv, nm=nm, pose=pose, x=x: self._character(cv, nm, t, pose, x), z=z)
            for pid in held_by.get(nm, []):
                g.node(f"held:{pid}", layer, lambda cv, pid=pid: self.world.draw(cv, pid, t, self.hand),
                       z=z + 0.001)
        for ev in self.tl.vfx:
            if not ev.start <= t < ev.end:
                continue
            lay = "screen" if ev.kind in SCREEN_KINDS else effect_layer(ev)
            if lay == "screen" or (ev.who not in xs and not ev.pos):
                g.node(f"vfx:{ev.kind}", Layer.VFX, lambda cv, ev=ev: self.effects.draw(
                    cv, ev, t, LW / 2, LH * 0.45, 120, 1, (LW, LH)), z=1, space="screen")
                continue
            layer, z = (Layer.FURNITURE, 100.0) if lay == "behind" else (Layer.VFX, 0.0)
            if ev.who in xs:
                ax, ay, r, fd = self.anchor(ev.who, t, ev.anchor)
                g.node(f"vfx:{ev.kind}", layer, lambda cv, ev=ev, ax=ax, ay=ay, r=r, fd=fd:
                       self.effects.draw(cv, ev, t, ax, ay, r, fd), z=z)
            else:
                r = 150 * self.stage.body_w / 300
                g.node(f"vfx:{ev.kind}", layer, lambda cv, ev=ev, r=r: self.effects.draw(
                    cv, ev, t, ev.pos[0], ev.pos[1], r), z=z)
        # captions avoid the focus face; bubbles sit over the speaker's head
        avoid = []
        if focus in xs:
            hx, hy, r, _ = self.anchor(focus, t, "head")
            sx_, sy_ = view.to_screen(hx, hy)
            rr = r * zoom * 1.1
            avoid.append(skia.Rect(sx_ - rr, sy_ - rr, sx_ + rr, sy_ + rr))
        cap = next((ev for ev in self.tl.captions if ev.start <= t < ev.end + 0.12), None)
        cap_bottom = 0.0
        if cap is not None:
            top = self.captions.placement(cap.text, avoid)
            if top < LH / 2:
                cap_bottom = self.captions.box(cap.text, top).bottom()
            g.node("caption", Layer.CAPTIONS, lambda cv: self.captions.draw(cv, cap, t, avoid), z=1,
                   space="screen")
        for ln in self.tl.lines:
            if ln.start - 0.1 <= t < ln.end + 0.45 and ln.who in xs:
                hx, hy, r, _ = self.anchor(ln.who, t, "head")
                bx = (hx - cx) * zoom + LW / 2
                if not 0 <= bx <= LW:       # speaker's head out of frame (the camera is still
                    continue                # on its way): never pin the line on someone else
                by = (hy - r * 1.25 - cy) * zoom + LH / 2
                by = max(by, cap_bottom + 260, TOP_SAFE + 220)
                by = min(by, LH * 0.62)
                text = self._line_text(ln)
                g.node(f"bubble:{ln.who}", Layer.CAPTIONS, lambda cv, bx=bx, by=by, text=text, ln=ln:
                       self.bubbles.draw(cv, bx, by, text, ln.start, ln.end, t), space="screen")
        g.node("vignette", Layer.OVERLAY, self._vignette, space="screen")
        return g, view

    def frame(self, c, t):
        g, view = self.build_graph(t)
        c.clear(skia.ColorWHITE)
        c.save()
        c.scale(self.k, self.k)
        g.render(c, view)
        c.restore()

    def _line_text(self, ln):
        if ln.text:
            return ln.text
        for b in self.tl.beats:
            for a in b["actions"]:
                if a["who"] == ln.who and a["say"] and b["start"] <= ln.start < b["end"]:
                    return a["say"]
        return ""

    def draw_order(self, t: float) -> list[str]:
        """Names of the draw calls of frame t in the order they run (for tests)."""
        return self.build_graph(t)[0].order()

    # -- sound -----------------------------------------------------------------------
    def soundtrack(self, path, library=None, stems_dir=None) -> dict:
        from audio import shorts_mixer as M
        from audio.sfx_library import SfxLibrary
        lib = library or SfxLibrary(log=self.log)
        cfg = lib.mix_config()
        triggers = M.triggers_from_events(self.tl.sounds, lib, seed=self.seed)
        voices = [M.Trigger(Path(ln.wav), ln.start, float(cfg["voice_gain"]), name="voice")
                  for ln in self.tl.lines if ln.wav and Path(ln.wav).exists()]
        beds = []
        mus = self.tl.music or {}
        spec = mus.get("beds") or [{"mood": mus.get("mood", "funny"), "start": 0, "end": self.duration}]
        for k, bd in enumerate(spec):
            f, vol = lib.music(bd.get("mood", "funny"), self.seed + k)
            a = max(0.0, float(bd.get("start", 0)))
            b = min(self.duration, float(bd.get("end", self.duration)))
            if b - a > 0.3:
                beds.append(M.Bed(f, a, b, float(bd.get("volume_db", vol)), float(cfg["music_fade"])))
        stats = M.mix(triggers, voices, beds, self.duration, path, self.work / "audio", cfg,
                      stems_dir=stems_dir)
        stats["sfx_origins"] = {s.name: lib.resolve(s.name).origin for s in self.tl.sounds}
        stats["auto_cues"] = len(self.cue_sheet.entries) if self.cue_sheet else 0
        return stats

    def render(self, out_path, workers: int | None = None, **kw) -> Path:
        from shorts.render import render_short
        return render_short(self, out_path, workers=workers, **kw)

    def metadata(self) -> dict:
        return {"title": self.skit["title"], "location": self.skit["location"],
                "characters": self.names, "duration": round(self.duration, 3),
                "fps": self.fps, "frames": self.frames, "width": self.W, "height": self.H,
                "mode": self.mode, "style": self.style, "cartoon": sorted(self.cartoon),
                "acts": sorted({b.get("act") or "" for b in self.tl.beats} - {""}),
                "beats": len(self.tl.beats), "shots": len(self.tl.shots),
                "captions": [c.text for c in self.tl.captions],
                "sounds": [{"name": s.name, "t": s.t} for s in self.tl.sounds],
                "vfx": sorted({v.kind for v in self.tl.vfx}),
                "lines": [{"who": ln.who, "start": round(ln.start, 2), "end": round(ln.end, 2),
                           "voiced": bool(ln.wav)} for ln in self.tl.lines]}
