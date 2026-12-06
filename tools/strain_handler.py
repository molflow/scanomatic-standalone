from collections.abc import Hashable, Sequence
from typing import Literal

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.figure import Figure
from numpy.typing import DTypeLike

from scanomatic.io.logger import get_logger
from scanomatic.io.meta_data import MetaData2

_logger = get_logger("Strain Handler Module")

_PLATE_STRING = "Plate {0}"

Strain = tuple[Hashable, ...]
Position = tuple[int, int, int]
StrainPositions = dict[Strain, list[Position]]
StrainStats = dict[Strain, dict[str, float | int]]


def loadCSV2Numpy(
    path: str,
    measure: str | int | slice = -1,
    delim: str = '\t',
    dtype: DTypeLike = float,
) -> np.ndarray | Literal[False] | None:
    """Loads a csv-file produced by QC as a numpy array of plates.

    Args:
        path:  The path to the csv-file

    Kwargs:
        measure:
            If `int`, the index of the column to be used to produce the
            array
            If `slice`, the slice of the data vector for each row to be used
            in the array.
            If `string`, the name of the column header

        delim:
            Column delimiter in the csv

        dtype:
            Type of data, default is `numpy.float`, if it is, unfilled values
            will be set to nan, else they will be zero of that data type
    """

    def _putInData(
        d: dict[int, dict[tuple[int, int], np.ndarray]],
        pos: Sequence[str],
        m: Sequence[str],
    ) -> None:
        plateI, xI, yI = list(map(int, pos))
        if plateI not in d:
            d[plateI] = {}
        d[plateI][(xI, yI)] = np.asarray(m, dtype=dtype)

    fs = open(path, 'r')

    h = fs.readline().split(delim)

    if isinstance(measure, str):
        for i, colH in enumerate(h):
            if colH == measure:
                measure = slice(i, i + 1)
                break

        if isinstance(measure, str):
            fs.close()
            _logger.error(
                "{0}: Could not find {1} among headers {2}".format(
                    path,
                    measure,
                    h,
                ),
            )
            return False
    elif isinstance(measure, int):
        if measure <= 0:
            measure = slice(measure, None)
        else:
            measure = slice(measure, measure + 1)

    dataDict: dict[int, dict[tuple[int, int], np.ndarray]] = {}
    rowLength = 0
    for row in fs:

        rowList = row.split(delim)
        try:
            _putInData(
                dataDict,
                rowList[:3],
                rowList[measure],
            )
            if rowLength == 0:
                rowLength = len(rowList)
        except ValueError:
            _logger.info("{0}: Not data row, could be headers {1}".format(
                path,
                rowList,
            ))
        except IndexError:
            _logger.info("{0}: Unexpeded length of row {1}".format(
                path,
                rowList,
            ))

    fs.close()

    nPlate = max(dataDict) + 1
    data: list[np.ndarray | None] = []

    measures = len(range(*measure.indices(rowLength)))

    for plateI in range(nPlate):
        if plateI in dataDict:
            pMeasures = dataDict[plateI]
            rows, columns = zip(*pMeasures)
            plate = np.zeros((max(rows) + 1, max(columns) + 1, measures), dtype=dtype)

            if dtype is float:
                plate *= np.nan

            data.append(plate)
            for position, values in pMeasures.items():
                try:
                    plate[position][...] = values
                except (TypeError, ValueError, IndexError):
                    _logger.critical(
                        "%s: Unexpected data for shape %s, plate %s pos %s: %s",
                        path, plate.shape, plateI, position, values,
                    )
                    return None
        else:
            data.append(None)

    return np.array(data)


def uniques(
    metaData: MetaData2,
    forcePlatewise: bool = False,
    slicer: slice | int | None = None,
) -> StrainPositions:
    """Generates a dictionary lookup for unique strains and the positions
    they occur in.

    Args:
        metaData: Instance of metadata

    Kwargs:
        forcePlatewise:
            If strains sharing same name on different plates should be
            considered different strains (good if having different
            media on different plates but no difference in metadata).

        slicer: Either a slice or an argument passable to slice for
                subselecting columns of metadata that is to be evaluated
                for uniqueness

    Returns:
        A dictionary with unique keys and lists of positions that they
        occur on
    """
    _uniques: StrainPositions = {}
    if not isinstance(slicer, slice):
        slicer = slice(slicer)

    for pos in metaData.generate_coordinates():

        strain = tuple(metaData(*pos))[slicer]

        if forcePlatewise:
            strain += (_PLATE_STRING.format(pos[0]),)

        if strain not in _uniques:
            _uniques[strain] = [pos]
        else:
            _uniques[strain].append(pos)

    return _uniques


def filterUniquesOnPlate(
    uniqueDict: StrainPositions,
    plate: int,
) -> StrainPositions:
    """If forcePlatewise was true when getting uniques, this method
    returns the uniques of a specific plate.

    Args:
        uniqueDict:  A dict containing unique identifiers and position
            lists as returned by the unique method

        plate:    A plate to return uniques dict for
    """
    plate_name = _PLATE_STRING.format(plate)
    return {k: v for k, v in list(uniqueDict.items()) if k[-1] == plate_name}


def splitStrainsPerPlates(strainDict: StrainPositions) -> list[StrainPositions]:
    """If `forcePlatewise` was `True`, this will make an ordered list with
    each plate's info in a separate item.

    Parameters
    ----------

    strainDict: A dict with strain meta-data as keys

    Returns
    -------

    A 4 long list with a subset of the input dict matching each plate
    """

    return [filterUniquesOnPlate(strainDict, p) for p in range(4)]


def getDataPerUnique(
    uniqueDict: StrainPositions,
    dataObject: np.ndarray,
    measure: int | slice | None = None,
) -> dict[Strain, np.ndarray]:
    """Collects all measures for each strain

    Args:
        uniqueDict:  A dict containing unique identifiers and position
            lists as returned by the unique method

        dataObject:   An object exposing basic numpy array interface
            and hold relevant position based data.

    Kwargs:
        measure:    Either a slice or an argument passable to slice for
            subselecting measure type that is to be evaluated for uniqueness

    Returns:
        Dict of all measures
    """
    if not isinstance(measure, slice):
        measure = slice(measure)

    _measures: dict[Strain, np.ndarray] = {}
    easeMode = dataObject.ndim == 3

    for strain, positions in uniqueDict.items():
        if easeMode:
            vals = dataObject[
                tuple(map(np.array, zip(*positions)))
            ][..., measure]
        else:
            vals = []
            for p, r, c in positions:
                vals.append(dataObject[p][r, c])

            vals = np.array(vals)[..., measure]

        _measures[strain] = vals

    return _measures


def generalStatsOnStrains(
    uniqueDict: StrainPositions,
    dataObject: np.ndarray,
    measure: int | slice | None = None,
) -> StrainStats:
    """Collects basic stats on strains independent on plate (if not part
    of strain info). And presents their basic statistics.

    Args:
        uniqueDict:  A dict containing unique identifiers and position
            lists as returned by the unique method

        dataObject:   An object exposing basic numpy array interface
            and hold relevant position based data.

    Kwargs:
        measure:    Either a slice or an argument passable to slice for
            subselecting measure type that is to be evaluated for uniqueness

    Returns:
        Dict of dicts that hold relevant stats per strain
    """

    _stats: StrainStats = {}

    for strain, vals in getDataPerUnique(
        uniqueDict,
        dataObject,
        measure=measure,
    ).items():
        finVals = vals[np.isfinite(vals)]
        _stats[strain] = {
            "n": vals.size,
            "nans": vals.size - finVals.size,
            "mean": finVals.mean(),
            "std": finVals.std(ddof=1),
            "cv": finVals.std(ddof=1) / finVals.mean(),
        }
    return _stats


def getArray(strainStatsDict: StrainStats, key: str) -> tuple[list[Strain], np.ndarray]:
    """Produces an array of the stats-measure over all strains.

    Args:
        strainStatsDict: A dict as returned from generalStatsOnStrains

        key:   A known strain stats key such as e.g. 'mean' or 'cv'

    Returns:
        The corresponding key value for all strains
    """

    return (
        list(strainStatsDict.keys()),
        np.array([s[key] for s in list(strainStatsDict.values())]),
    )

#
# PLOTTERS
#


def plotRndStrains(
    uniqueDict: StrainPositions,
    dataObject: np.ndarray,
    forceInclude: Strain | None = None,
    measure: int | slice | None = None,
    n: int = 10,
    fig: Figure | None = None,
    showFig: bool = True,
) -> Figure:
    D = getDataPerUnique(uniqueDict, dataObject, measure=measure)

    Dkeys = list(D.keys())
    Dkeys = [Dkeys[i] for i in np.random.permutation(len(Dkeys))]
    if (forceInclude is not None and forceInclude in uniqueDict):
        Dkeys = [k for k in Dkeys if k != forceInclude]
        Dkeys[0] = forceInclude

    if fig is None:
        fig = plt.figure()

    fig.clf()
    ax = fig.gca()

    ax.boxplot([D[key].ravel() for key in Dkeys[:n]])
    ax.set_xticklabels([", ".join(map(str, label)) for label in Dkeys[:n]])

    offset = (ax.get_ylim()[1] - ax.get_ylim()[0]) / 30.0
    axTop = ax.get_ylim()[1]

    for i in range(10):

        d = D[Dkeys[i]]
        uB = d[np.isfinite(d)].max()
        lB = d[np.isfinite(d)].min()

        ax.annotate(
            "n {0}".format(np.isfinite(d).sum()),
            (
                i + 0.75,
                (uB + offset) < axTop and (uB + offset) or (lB - offset),
            )
        )

    if showFig:
        fig.show()

    return fig
