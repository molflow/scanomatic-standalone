from __future__ import annotations

import random
from collections.abc import Iterator, Sequence
from itertools import permutations

try:
    from matplotlib import colors as mplColors
    MATPLOTLIB = True
except ImportError:
    MATPLOTLIB = False


def get(
    N: int,
    *,
    base: Sequence[float] | mplColors.Colormap | None = None,
    alpha: float | None = None,
) -> Iterator[tuple[float, ...]]:
    """Generator that produces a colorseries of length N.

    Parameters:

        N   the number of colors requested

    Optional parameters:

        alpha
            If alpha is submitted and not set to None, this value
            will be added as the fourth value of the RGBA tuple,
            else RGB tuples will be generated

        base
            Either a RGB or RGBA tuple to base the colorgeneration
            on or a matplotlib color-map from which N evenly spaced
            colors will be sampled.
    """

    if MATPLOTLIB and isinstance(base, mplColors.Colormap):
        for n in range(N):
            yield base(n * float(base.N) / N)
        return

    if base is None:
        random.seed()
        base = [random.random() for _ in range(3)]

    if not callable(base):
        summary = sum(v ** 2 for v in base[:3]) ** 0.5
        cV = [v / summary for v in base[:3]]
        maxV = max(cV)
        cV = [v / maxV for v in cV]
        n = 0

        while True:
            for v in permutations(cV):
                if n < N:
                    if alpha is not None:
                        yield tuple(v) + (alpha, )
                    else:
                        yield tuple(v)
                else:
                    break

                n += 1

            if n >= N:
                break
            cV = [0.5 * v for v in cV]
