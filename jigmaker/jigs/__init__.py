"""Jig builders: pure functions from a stock shape (+ the part, the side, the steps or faces, and the jig's
settings) to printable shapes. Nothing here touches a FreeCAD document."""


class JigResult(object):
    """What a builder hands back: the shape (all pieces), a name per piece, problems, and notes on use."""

    def __init__(self, shape=None, warnings=(), notes=(), names=(), bench=()):
        import Part
        self.shape = shape if shape is not None else Part.Shape()
        self.warnings = list(warnings)
        self.notes = list(notes)
        self.names = list(names)
        # per piece: the Placement that stands it the way it's used on the bench (global -> bench); empty = the
        # jig's Direction up
        self.bench = list(bench)

    @classmethod
    def of(cls, res):
        """From a builder's (shape, warnings, notes[, names]) tuple."""
        if isinstance(res, JigResult):
            return res
        shape, warnings, notes = res[0], res[1], res[2]
        return cls(shape, warnings, notes, res[3] if len(res) > 3 else (), res[4] if len(res) > 4 else ())

    @property
    def ok(self):
        return self.shape is not None and not self.shape.isNull()
