"""Capture old sketch/checkpoint behavior without a production bypass."""
from unittest.mock import patch

from atelier.ai import phases


def start_legacy_sketch():
    """Make new fixture work match an old save; resume uses the real saved plan."""
    draw = phases.draw

    def seeded(*args, **kwargs):
        if not kwargs.get("resume"):
            kwargs["ink_first"] = False
        return draw(*args, **kwargs)

    return patch.object(phases, "draw", side_effect=seeded)
