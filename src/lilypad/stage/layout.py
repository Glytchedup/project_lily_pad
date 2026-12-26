"""Where everything on the page goes, in pixels, for one screen size."""

from __future__ import annotations

from statistics import median

from ..lighting.keymap import COLS, position

#: Sideways nudge per keyboard row, in columns, so keys that share a column (F, R and C)
#: open side by side as a small tuft instead of as one flower.
_ROW_NUDGE = (0.0, 0.18, -0.36, 0.0, 0.36, -0.18)
#: Grass blades stand well proud of the bank, so the crest is a median over this width.
_CREST_WINDOW = 0.02
#: Clear page between a word's lowest ink and the top of an open daisy, in pixels.
_DAISY_CLEAR = 3


class Layout:
    def __init__(self, size: tuple[int, int]) -> None:
        self.size = self.w, self.h = w, h = size
        self.centre_x = w // 2

        self.disc_centre = (w // 2, round(0.36 * h))
        self.disc_radius = round(0.29 * h)
        self.disc_edge = max(2.0, 0.012 * h)
        self.disc_sink = round(0.12 * h)

        self.word_baseline = round(0.875 * h)
        self.word_size = round(0.20 * h)
        self.word_width = round(0.50 * w)

        self.lily_at = (round(0.095 * w), round(0.955 * h))
        self.lily_height = 0.30 * h
        self.pip_at = (round(0.905 * w), round(0.972 * h))    # bottom of his canvas
        self.pip_height = 0.21 * h / 0.88                     # canvas; the figure is 0.21 H
        self.pad_height = round(0.075 * h)
        self.pad_bottom = round(0.985 * h)

        self.daisy_foot = round(0.995 * h)
        self.daisy_height = round(0.085 * h)

        self._crest = [self.drawn_crest(x) for x in range(w)]

    def px(self, fraction: float) -> int:
        """A distance given as a fraction of the screen height."""
        return round(fraction * self.h)

    # ------------------------------------------------------------- the bank

    def lower_daisies(self, word_bottom: int, daisy_rise: int) -> None:
        """Keep open daisies below the words (``word_bottom``: the row under the lowest ink of
        any of them). The word stays put; a daisy's stem may run off the bottom of the screen."""
        self.daisy_foot = max(self.daisy_foot, word_bottom + _DAISY_CLEAR + daisy_rise)

    def drawn_crest(self, x: float) -> float:
        """The lip of the code-drawn bank."""
        half = 0.5 * self.w
        return self.h * (0.65 + 0.07 * ((x - half) / half) ** 2)

    def set_crest(self, samples: dict[int, float]) -> None:
        """Take the lip measured on a painted bank: ``{column: y}``, at any even spacing."""
        columns = sorted(samples)
        reach = _CREST_WINDOW * self.w / 2
        smooth = [median(samples[c] for c in columns if abs(c - x) <= reach) for x in columns]
        out, i = [], 0
        for x in range(self.w):
            while i + 1 < len(columns) and columns[i + 1] <= x:
                i += 1
            if i + 1 < len(columns) and x >= columns[i]:
                u = (x - columns[i]) / (columns[i + 1] - columns[i])
                out.append(smooth[i] + (smooth[i + 1] - smooth[i]) * u)
            else:
                out.append(smooth[i])
        self._crest = out

    def crest(self, x: float | None = None) -> float:
        """Screen y of the bank's lip at column ``x`` (the centre by default), grass smoothed out."""
        x = self.centre_x if x is None else x
        return self._crest[max(0, min(self.w - 1, round(x)))]

    # ----------------------------------------------------------- the daisies

    def daisy_x(self, key: str) -> int:
        """A key's own place along the foot of the page, under its keyboard column."""
        row, col = position(key)
        across = min(1.0, max(0.0, (col + _ROW_NUDGE[row]) / (COLS - 1)))
        return round((0.20 + 0.60 * across) * self.w)

    @staticmethod
    def daisy_colour(key: str, colours: int) -> int:
        return position(key)[1] % max(1, colours)
