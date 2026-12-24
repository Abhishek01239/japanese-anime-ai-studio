# Acting and secondary motion (C5)

What makes the cutout puppet feel alive instead of mechanically moved. The code
is in `animation/cartoon/`:

| File | Purpose |
|---|---|
| `acting.py` | `hand_shapes`, the `ActingPerformer` acting beats, and the pose-level follow-through |
| `secondary.py` | part springs: hair, cap, clothing and hands |
| `smear.py` | smear frames |
| `props_bridge.py` | grip points and prop motion |

The contracts are in SHARED_INTERFACES §14.2. Nothing in `animation/rig2d`
changes, and the art is untouched.

Like the rest of the engine, a frame depends only on t. Every spring is
simulated afresh each frame, over the last 0.5 to 0.6 s sampled through
`pose_at`. Shards and retries can therefore render frames in any order.

## Secondary motion

| Motion | Where | How |
|---|---|---|
| Hair follow-through | `secondary.chain_angles` | A damped spring per part, pulled toward the head bone. Inertia from the head's sideways acceleration, including the stage move (`ctx.extras["x_at"]`), so hair flies back when a run starts and forward when it stops. Gravity keeps it hanging on a tilted head. A flick while rising. |
| Cap | `secondary` | A stiff, small spring (±4°) |
| Clothing and sleeves | `secondary` | Any `clothing_*` layer gets a spring on its own bone. Max's shirt and sleeves are painted into the torso and arm art, so for Max this needs C1 to split out a hem or sleeve layer (no code change). |
| Hands | `secondary` | The hand flops after the forearm (±24°) |
| Head overlap | `ActingPerformer.pose` | The head's world angle lags and overshoots the body's lean |
| Arm follow-through | `ActingPerformer.pose` | Each forearm trails its upper arm. This is FK only; IK reaches stay on target. |
| Body settling | `ActingPerformer.pose` | Lean and squash overshoot when a move stops |
| Breathing | rig and `ActingPerformer.pose` | The rig's chest rise, plus a small head nod |
| Eye movement | `ActingPerformer.pose` and the beats | Micro-saccades about every 0.9 s. The eyes lead the head on a double take and follow a falling prop. |

Each spring's parameters can be set per part in `character.json`, under
`"secondary": {"hair_back": {...}}`. The keys are `stiffness` (or `freq`),
`damping` (or `zeta`), `gravity`, `accel`, `lift`, `max_angle` and `bone`.

## Cartoon acting

`ActingPerformer` is C2's `CartoonPerformer` plus these beats. Each one has
anticipation, the action with overshoot, and follow-through.

| Beat | Acting |
|---|---|
| `notice` | Double take: the eyes catch it, the head glances and looks away, a blink, a dip away (anticipation), then the head snaps back with overshoot and a surprised face. |
| `pause` | Dramatic pause: the last pose held, alive (a slow drift, breath), with no blink. |
| `react` | Startle: a dip, a recoil back with a little hop and the hands at the chest, then settling to curious. |
| `take` | Surprise take: a crouch, a pop up and back with the arms flung out, a tremble in the hold, then a settle. |
| `pickup` | Anticipation, then a reach while squatting, a hover, the grip closing (`attach_time`), and a lift with overshoot. With `rig=` the feet stay planted by IK (the hips drop over bent knees), and a settle step after the lift ends on the idle stance. |
| `inspect` | The prop held up, the head tilted, the eyes on it. |
| `drop`, `catch`, `carry` | A release with a flick (`release_time`), a catch with the arm giving (`catch_time`), and a walk with the prop held. |
| `gesture` | Picked by emotion: thumbs up (happy), fist shake (angry), hands to chest (sad), hands up (scared), hands to cheeks (surprised), shrug (curious). |

Weight shifts come from the beats (a crouch in a pickup, a lean back in a take)
and from the rig's idle weight shift. Expression changes are per beat, and per
moment inside one: a double take goes neutral, then surprised, then curious.
Every other action (walk, run, throw, wave, point, ...) is unchanged.

## Hands

`hand_shapes(pose, ctx)` picks one of `HAND_SHAPES` for each hand:

- `grip` while the hand holds a prop;
- the action's own hand: `point`, `wave`, `thumbs_up` (celebrate) or `fist` (run, fight);
- `fist` for an angry or determined hanging hand;
- `open` while reaching or gesturing;
- `relaxed` at rest.

Grabbing goes `open` (reach), then `grip` (closed on the prop), then `open` (release).

## Props

`PropTrack` moves a prop through `pickup`, `catch`, `drop`, `throw`, `place`
and `jiggle`. A prop never jumps:

- **Into a hand:** the gap closes in 0.16 s, then the prop follows the drawn
  hand's grip point exactly (`grip_point` includes the follow-through and
  the smear).
- **Drop:** starts with the hand's velocity, falls to the `floor`, bounces once
  and rests.
- **Throw:** flies a parabola that ends exactly in the catching hand.

There is no physics engine: the motion is just a parabola and one bounce.

## Smears

`smear_for` stretches a limb along its motion, by up to
`smear.max_stretch` (1.6 for Max), when its tip moves faster than a threshold:

| Part | Threshold (× `smear.min_speed`) |
|---|---|
| Arms | 1.5 |
| Head | 0.72 |
| Legs | 0.6 |

A sudden turn stretches the whole figure sideways. Smears appear only on the
first 3 frames of a fast move, then stop, even if the move continues. In the
demo scene, 8 of 300 frames smear: the walk's end, the recoil, the start of the
pickup, the lift, and the take.

## Integration (C2's puppet)

`puppet.py` calls `secondary.chain_angles` and `smear.smear_for` once per frame
(`motion_state`, kept in `ctx.extras`). It applies the smears to the parts, the
hands, the face and the whole figure. It falls back to
`motion.overlap_angles` without C5.

Fixed on the way: `part_matrix(extra=...)` turned a part the wrong way when its
art was not flipped. So the follow-through led the bone instead of trailing it
on right-facing, un-mirrored shots. `extra` is now in rig degrees, the same
either way.

## Preview

```bash
python scripts/cartoon/acting_preview.py
```

Writes to `output/cartoon/acting/`:

- `acting_scene.mp4`: the 10 s scene;
- `keyframes.png`: before (C2's rig alone) and after (C5);
- `smears.png`;
- `metrics.json`;
- `soundtrack.wav`: footsteps on the foot plants, reaction sounds and ducked music, at −14 LUFS;
- with `--portrait`, `acting_scene_1080x1920.mp4` for Shorts.
