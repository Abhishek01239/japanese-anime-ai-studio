"""Scene graph: every visible thing of a frame is a node, drawn in strict layer order.

    0 background · 1 background decorations · 2 furniture and props
    3 rear characters · 4 main characters · 5 foreground characters
    6 particles and VFX · 7 captions and overlays (8: final overlays, the vignette)

A node has a layer, a depth `z` inside its layer, a space (`world` nodes are
drawn through the camera, `screen` nodes in frame pixels) and a transform:
position, rotation, scale and opacity, applied around its own origin. The
draw function paints the node in its local coordinates.

Order is (layer, z, insertion order), so the result never depends on dict
or set ordering: the same scene always draws the same way, frame after frame
and in every parallel render worker. Children inherit their parent's
transform and are drawn right after it, in the parent's slot.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import skia

from shorts.layers import Layer


@dataclass
class SceneNode:
    name: str
    layer: Layer
    draw: Callable | None = None      # draw(canvas) in local coordinates
    z: float = 0.0
    space: str = "world"              # world (through the camera) | screen (frame pixels)
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0             # degrees, clockwise
    scale: float = 1.0
    opacity: float = 1.0
    visible: bool = True
    children: list = field(default_factory=list)
    seq: int = 0

    def add(self, child: "SceneNode") -> "SceneNode":
        child.seq = len(self.children)
        self.children.append(child)
        return child

    @property
    def transformed(self) -> bool:
        return bool(self.x or self.y or self.rotation or self.scale != 1.0)

    def paint(self, canvas):
        if not self.visible or self.opacity <= 0.0:
            return
        layer = self.opacity < 0.999
        if layer:
            canvas.saveLayer(None, skia.Paint(Alpha=int(255 * max(0.0, min(1.0, self.opacity)))))
        elif self.transformed:
            canvas.save()
        if self.transformed:
            canvas.translate(self.x, self.y)
            if self.rotation:
                canvas.rotate(self.rotation)
            if self.scale != 1.0:
                canvas.scale(self.scale, self.scale)
        if self.draw is not None:
            self.draw(canvas)
        for ch in sorted(self.children, key=lambda n: (n.z, n.seq)):
            ch.paint(canvas)
        if layer or self.transformed:
            canvas.restore()


@dataclass
class View:
    """Camera for world nodes: world point (cx, cy) at the frame centre, zoomed, shaken."""
    cx: float
    cy: float
    zoom: float
    shake_x: float = 0.0
    shake_y: float = 0.0
    frame_w: float = 1080
    frame_h: float = 1920

    def apply(self, canvas):
        canvas.translate(self.frame_w / 2 + self.shake_x, self.frame_h / 2 + self.shake_y)
        canvas.scale(self.zoom, self.zoom)
        canvas.translate(-self.cx, -self.cy)

    def to_screen(self, wx: float, wy: float) -> tuple[float, float]:
        return ((wx - self.cx) * self.zoom + self.frame_w / 2 + self.shake_x,
                (wy - self.cy) * self.zoom + self.frame_h / 2 + self.shake_y)

    def to_world(self, sx: float, sy: float) -> tuple[float, float]:
        return ((sx - self.frame_w / 2 - self.shake_x) / self.zoom + self.cx,
                (sy - self.frame_h / 2 - self.shake_y) / self.zoom + self.cy)


class SceneGraph:
    """The nodes of one frame. Build it, then `render(canvas, view)`."""

    def __init__(self):
        self.nodes: list[SceneNode] = []

    def add(self, node: SceneNode) -> SceneNode:
        node.seq = len(self.nodes)
        self.nodes.append(node)
        return node

    def node(self, name: str, layer: Layer, draw=None, **kw) -> SceneNode:
        return self.add(SceneNode(name, layer, draw, **kw))

    def ordered(self) -> list[SceneNode]:
        return sorted(self.nodes, key=lambda n: (int(n.layer), n.z, n.seq))

    def order(self) -> list[str]:
        return [n.name for n in self.ordered()]

    def layer_of(self, name: str) -> Layer | None:
        return next((n.layer for n in self.nodes if n.name == name), None)

    def in_layer(self, layer: Layer) -> list[SceneNode]:
        return [n for n in self.ordered() if n.layer == layer]

    def render(self, canvas, view: View | None = None):
        for n in self.ordered():
            if n.space == "world" and view is not None:
                canvas.save()
                view.apply(canvas)
                n.paint(canvas)
                canvas.restore()
            else:
                n.paint(canvas)
