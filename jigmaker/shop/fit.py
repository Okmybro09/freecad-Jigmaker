"""Turning the printed fit-test coupon into settings.

The coupon has three rows of guide holes at HoleCompensation - STEP, as set, and + STEP (1, 2 and 3 dots), and a
square pocket for a 20 mm bar at the jig's Clearance. You say which row your drills fit best, and how the bar fit
the pocket; this works out the new numbers.
"""
STEP = 0.1
ROWS = ("1 dot", "2 dots", "3 dots")
HOLE_CHOICES = ROWS + ("All too tight", "All too loose")
POCKET_CHOICES = ("Good: slides in, doesn't wobble", "Too tight", "Too loose (wobbles)", "Didn't check")


def row_values(comp):
    """The hole compensation of each coupon row."""
    return [round(comp + dc, 3) for dc in (-STEP, 0.0, STEP)]


def result(comp, hole_choice, clearance, pocket_choice):
    """-> (new hole compensation, new clearance, [what to do next])."""
    notes = []
    vals = row_values(comp)
    if hole_choice in ROWS:
        new_comp = vals[ROWS.index(hole_choice)]
    elif hole_choice == "All too tight":
        new_comp = comp + 2 * STEP
        notes.append("Print a new coupon (Post process again) to check the bigger holes.")
    else:
        new_comp = comp - 2 * STEP
        notes.append("Print a new coupon (Post process again) to check the smaller holes.")
    new_comp = round(min(0.6, max(-0.3, new_comp)), 3)
    new_clr = clearance
    if pocket_choice == "Too tight":
        new_clr = clearance + 0.1
    elif pocket_choice.startswith("Too loose"):
        new_clr = max(0.05, clearance - 0.1)
    new_clr = round(new_clr, 3)
    return new_comp, new_clr, notes
