"""Camera paths derived from screenplay camera directions."""
from __future__ import annotations


def camera_path(camera_text: str):
    """Return f(t)->(zoom, pan_x_fraction, pan_y_fraction) for t in [0,1]."""
    text = (camera_text or "").lower()

    def ease(t):
        return t * t * (3 - 2 * t)

    if "zoom out" in text or "pull back" in text:
        return lambda t: (1.18 - 0.18 * ease(t), 0.0, 0.0)
    if "push in" in text or "zoom in" in text or "close" in text:
        return lambda t: (1.0 + 0.16 * ease(t), 0.0, -0.02 * ease(t))
    if "pan right" in text:
        return lambda t: (1.08, -0.05 + 0.10 * ease(t), 0.0)
    if "pan left" in text:
        return lambda t: (1.08, 0.05 - 0.10 * ease(t), 0.0)
    if "tracking" in text or "follow" in text:
        return lambda t: (1.06, -0.06 + 0.12 * ease(t), 0.0)
    if "wide" in text:
        return lambda t: (1.0 + 0.04 * ease(t), 0.0, 0.0)
    return lambda t: (1.03 + 0.03 * ease(t), 0.0, 0.0)
