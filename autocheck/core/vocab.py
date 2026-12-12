"""Shared vocabulary: the same words are used in training captions, test prompts and DSG questions.

Change a color, material or part here and both check_coverage.py and the DSG question
generator pick it up.
"""

COLORS = {"white", "beige", "gray", "black", "brown", "dark blue", "light green", "gold"}
MATERIALS = {"light wood", "dark wood", "painted wood", "metal", "wicker", "fabric", "velvet", "ceramic"}

# material -> colors it can be combined with (empty = no color, the name already says it)
PAIRING = {
    "light wood": set(),
    "dark wood": set(),
    "painted wood": {"white", "beige", "gray", "black", "dark blue", "light green"},
    "metal": {"black", "gold", "brown", "white"},
    "wicker": {"beige", "brown", "black", "white"},
    "fabric": COLORS - {"gold"},
    "velvet": set(COLORS),
    "ceramic": set(COLORS),
}

_WOOD = {"light wood", "dark wood", "painted wood"}
_SMALL_METAL = {"black", "gold", "brown"}

# furniture -> part -> (main part?, optional?, colors allowed, materials allowed)
SPEC = {
    "nightstand": {
        "body":          (True,  False, COLORS, _WOOD | {"wicker"}),
        "top":           (False, False, COLORS, _WOOD),
        "drawer fronts": (False, False, COLORS, _WOOD | {"wicker"}),
        "handles":       (False, False, _SMALL_METAL, {"metal", "light wood"}),
        "legs":          (False, True,  _SMALL_METAL | {"white"}, {"metal", "light wood", "dark wood"}),
    },
    "lamp": {
        "shade": (False, False, COLORS, {"fabric", "wicker", "ceramic"}),
        "stand": (True,  False, COLORS, {"metal", "ceramic", "light wood"}),
        "base":  (False, False, COLORS, {"metal", "ceramic", "light wood", "dark wood"}),
        "arm":   (False, True,  _SMALL_METAL | {"white"}, {"metal", "light wood"}),
    },
    "bed": {
        "frame":     (True,  False, COLORS, _WOOD | {"metal", "velvet"}),
        "headboard": (False, False, COLORS, {"light wood", "dark wood", "wicker", "velvet", "fabric"}),
        "bedding":   (False, False, COLORS, {"fabric", "velvet"}),
        "pillows":   (False, False, COLORS, {"fabric", "velvet"}),
        "legs":      (False, True,  _SMALL_METAL, {"metal", "light wood", "dark wood"}),
    },
    "closet": {
        "body":    (True,  False, COLORS, _WOOD),
        "doors":   (False, False, COLORS, _WOOD | {"wicker"}),
        "handles": (False, False, _SMALL_METAL, {"metal", "light wood"}),
        "drawers": (False, True,  COLORS, _WOOD | {"wicker"}),
        "legs":    (False, True,  _SMALL_METAL | {"white"}, {"metal", "light wood", "dark wood"}),
    },
}

# colors / materials that are common in each style (used for in-style vs off-style scores)
STYLE_COMMON = {
    "japandi":    ({"white", "beige", "black", "brown", "light green"}, {"light wood", "wicker", "fabric", "ceramic"}),
    "industrial": ({"black", "brown", "gray"}, {"metal", "dark wood", "light wood", "fabric"}),
    "glam":       ({"white", "gold", "gray", "dark blue"}, {"velvet", "metal", "painted wood", "ceramic", "fabric"}),
}

# parts whose names are plural in English ("Are the handles ...?")
PLURAL_PARTS = {"drawer fronts", "handles", "legs", "pillows", "doors", "drawers"}


def main_part(furniture: str) -> str:
    """The part that whole-furniture words go to (body, stand, frame)."""
    for part, (is_main, _, _, _) in SPEC[furniture].items():
        if is_main:
            return part
    raise KeyError(f"no main part for {furniture}")


def is_optional(furniture: str, part: str) -> bool:
    return SPEC[furniture][part][1]
