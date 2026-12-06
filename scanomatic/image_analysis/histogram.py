from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike


class Histogram:
    def __init__(self, img: ArrayLike, run_at_init: bool = True, bins: int = 256) -> None:
        self.labels: np.ndarray | None = None
        self.counts: np.ndarray | None = None
        self.bins = bins

        if run_at_init:
            self.re_hist(img)

        # If image has more than one chanel it is trimmed to the first
        # It is possible to use img.mean(2).as_type(int) I think if it
        # is preffered

    def re_hist(self, img: ArrayLike) -> tuple[np.ndarray, np.ndarray]:

        img = np.asarray(img)

        if len(img.shape) == 3:

            img = img[:, :, 0]

        self.__checkSupport(img)

        self.nPixels = img.size
        self.labels, self.counts = self._hist(img)

        return (self.labels, self.counts)

    def __checkSupport(self, img: np.ndarray) -> None:

        if len(img.shape) == 3:

            raise NotImplementedError(
                "Support for color images is not yet supported by 'histogram'",
            )

    def _hist(self, img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        # if image is of type uint8:
        counts, labels = np.histogram(img, bins=self.bins+1)

        # Notice the rather peculiar organization of the return arguments
        # from np.histogram where 'bins'
        # has size len(counts)+1 size 'bins' is the bin EDGES

        return (labels, counts)


def otsu(
    histogram: Histogram | None = None,
    labels: ArrayLike | None = None,
    counts: ArrayLike | None = None,
) -> float | None:
    """Returns a threshold based according to Otsu's non-parametric
    method for two classes

    The output 'threshold' is the index to label should be interpreted as
    class0 = {labels<=threshold}
    and class1 = {lables>threshold}

    The function either takes a histogram class instance or two lists
    (labels and counts) as arguments.
    """

    if histogram is not None:
        labels = np.asarray(histogram.labels, dtype=np.float32)
        counts = np.asarray(histogram.counts, dtype=np.float32)

    elif labels is not None and counts is not None:
        labels = np.asarray(labels, dtype=np.float32)
        counts = np.asarray(counts, dtype=np.float32)

    else:
        return None

    # First compute muT = 'overall mean', mu2T= 'mean square'
    # and sumc ='sum of counts'

    muT = mu2T = sumT = 0.0
    nSlots = len(labels) - 1  # Since labels actually contains borders

    if nSlots == 0:
        return None

    for k in range(nSlots):
        count = counts[k]
        label = labels[k]
        muT += count * label
        mu2T += count * label ** 2
        sumT += count

    muT = muT / sumT
    mu2T = mu2T / sumT

    critValue = -1.0
    threshold = -1

    # Start checking through the labels/bins:
    #     Index 0 means properties of the zero:th class and
    #     index 1 for the second(upper) class:
    # The first check is for threshold = 0 so that only the
    # first element is in the zero:th class

    w0 = 0
    w1 = sumT
    mu0 = 0
    mu1 = muT

    for k in range(nSlots):
        if counts[k] > 0:

            wchange = counts[k]
            label = labels[k]
            change = wchange * label

            # incrementally change the values of mu0
            # and mu1 (first non-normalized):
            mu0 = (mu0 * w0 + change)
            mu1 = (mu1 * w1 - change)
            w0 = w0 + wchange
            w1 = w1 - wchange

            # normalize:
            mu0 = mu0 / w0

            if w1 > 0:  # if w1==0, we are finished

                mu1 = mu1 / w1
                critCand = w0 * w1 * (mu1 - mu0) ** 2

                if critCand > critValue:

                    critValue = critCand
                    threshold = label
                    """
                    mu0_opt = mu0
                    mu1_opt = mu1
                    w0_opt = w0
                    w1_opt = w1
                    S2B_opt = critValue / (sumT ** 2)
                    """

    return threshold  # , mu0_opt, mu1_opt, w0_opt,w1_opt, S2B_opt
