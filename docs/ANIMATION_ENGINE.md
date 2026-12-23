# Animation engine

Owner: Agent 1 (`.claude/agents/animation-engineer.md`). Contracts are in
`docs/SHARED_INTERFACES.md` §2 and §5.

## Pipeline for one character in one frame

```
Beat list (from shorts/choreo.py)
   │  Performer.pose(t)                         animation/rig2d/actions.py
   ├─ beat_at(t) → current Beat
   ├─ action_pose(action, t, beat) → Pose       per-state pose functions (_talk, _grab, _fall …)
   │     walking states: gait(distance) → planted foot targets, hip drop, arm swing
   ├─ blend from the previous beat             blend = max(state entry, _blend_for(prev, beat))
   │     w = ease(x) · smoothstep(x / 0.3)       soft start, the state's own overshoot curve
   ├─ clamp IK weights to 0..1
   ├─ _keep_hold                                a carrying hand stays on its hold point
   ├─ _follow_through                           head lags changes of speed
   ├─ look at speaker, mouth and visemes, idle life (breath, sway, eye darts), blink
   └─ (Pose, world x)
Performer.squash_at(t)                         landing or impact squash, anticipation dips
Character.solve(Pose) → joints                 animation/rig2d/rig.py (FK + two-bone IK)
StickFigure.draw(canvas, Pose)                 animation/rig2d/stick.py
```

Every step is a pure function of `t` and the performer's seed, so parallel
render workers that draw different frames agree exactly.

## Rig

| Part | Controls (on `Pose`) | Notes |
|---|---|---|
| Head | `head` (tilt), `turn`, `look`, `eye_x/eye_y`, `blink`, `emotion` (brows and eyes), `mouth` and `viseme` | squashes with the body (clamped to 0.9–1.1) |
| Torso | `lean`, `breath`, `squash`, `sway`, `lift` | `lean > 0` tilts toward screen right; the spine uses `vec(180 − lean)` |
| Arms | `l/r_arm`, `l/r_fore` (FK); `l/r_reach` + `l/r_reach_w` (IK target, 0 = FK, 1 = IK); `l/r_hand` (open, fist, point) | FK and IK angles blend the short way round (`ik.blend_angle`) |
| Legs | `l/r_leg`, `l/r_shin` (FK); `l/r_foot` planted targets and `hip_drop` | planted feet are solved with two-bone IK, knees bend forward |

**Two-bone IK** is `ik.two_bone(root, target, l1, l2, bend, min_angle=12)`:
- It keeps both bone lengths exact.
- An unreachable target is approached in a straight line.
- A target too close to the root is pushed out, so the joint never folds tighter than `min_angle`.
- `ik.interior_angle` and `ik.min_reach` are there for tests and constraints.

## State machine

`states.STATES` maps the required names to an action and an entry behaviour:
idle, breathing, blinking, talking, listening, thinking, pointing, walking, running, sneaking, tiptoeing, reaching, grabbing, holding, chewing, laughing, angry, shocked, confused, sad, celebrating, falling, recovering.
`states.resolve(name_or_action)` gives `State(action, entry, ease, impact, moving, emotion)`.

**Transitions:**
- **Blend time:** `max(state.entry, moved · peak_slope(ease) / LIMB_SPEED)`, where `moved` is the largest limb angle change between the two poses and `LIMB_SPEED` is 1300°/s. A small change keeps a snappy entry; arms going from down to up get about 0.4 s.
- **Curve:** the state's own curve (overshoot by default), multiplied by a smoothstep over the first 30 %, so the first frame never jumps.
- **Holding:** a hand that carries something keeps its hold point through every non-IK state. When it changes side (turning around) it moves there over 0.48 s. A new hold fades in over 0.55 s.

## Physics

| Effect | Where |
|---|---|
| Squash and stretch | `Performer.squash_at`: landing and impact kicks as damped springs, ±16 % limit; the draw scales x by 1/√s about the feet |
| Anticipation | a 5 % dip 0.12 s before a jump or run starts |
| Overshoot | `ease_out_back` and `ease_out_elastic` entries; spring settles |
| Landing deformation | fall and jump landings squash, then recover |
| Weight shift | gait `hip_drop`, lean into motion, sway |
| Head follow-through | `_follow_through`: the head tips against acceleration (±9°) |
| Secondary motion | hair swing, arm flail while falling, breath on the torso length |

## Cycles

`gait.gait(distance, style, leg)` is driven by **distance travelled, not by time**, so a foot stays on the floor while the body moves over it. Styles are walk, run, sneak and tiptoe, each with its own stride, lift, lean, arm swing and elbow bend.

Measured slide per stance, 1200 px at 30 fps: walk 0.9 px, run 1.0 px, sneak 0.2 px, tiptoe 0.2 px. The test limit is 4 px.

## Idle life

- breathing on a 3.6 s cycle
- blinks every 2.2–5 s, with an 18 % chance of a double blink: close in 0.06 s, fully shut for 0.07 s, open in 0.10 s
- eye darts, slow head drift and body sway

`IdleLifeTest` checks the pose never stays the same for 3 frames in a row.

## Example sequence (integrated, not a separate demo)

`animation/examples/state_showcase.json` is a 54 s story in the normal schema. Max goes through every state (walk, run, sneak, tiptoe, talk, listen, think, point, grab, hold, laugh, angry, shock, confused, sad, jump, celebrate, fall, recover) while Zoe reacts. Render it with the real pipeline:

```bash
python scripts/render_video.py --mode preview --story animation/examples/state_showcase.json --out output/animation_showcase
```

Last run: 810 frames at 540×960, 15 fps, rendered in 15 s, validation OK.

## Tests

```bash
python -m pytest -q tests/test_animation_rig.py tests/test_engine_animation.py
```

| Test file | Covers |
|---|---|
| `tests/test_animation_rig.py` | joint limits, limb lengths in every state, no foot sliding in 4 gaits, lean direction, landing squash bounds, anticipation, head follow-through, overshoot curves, smooth transitions between every pair of neighbouring states, holds surviving reactions, IK weights staying within 0–1, idle never frozen, full blinks, eye darts, determinism in any frame order, poses independent of frame rate |
| `tests/test_engine_animation.py` | easing curves, spring, smooth damp, bézier, two-bone IK, all states resolve and pose, squash limits |

## Known limits

- Only the arms use IK targets. The legs plant feet while walking, but there is no general foot IK on slopes or stairs, because sets are flat.
- Hand shapes are three (open, fist, point); there are no finger poses.
- The transition test checks neighbouring states in `STATES` order plus the story templates. Not every one of the 23×23 pairs is checked.
