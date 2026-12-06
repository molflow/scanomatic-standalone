from __future__ import annotations

import operator
from collections.abc import Callable
from itertools import product
from typing import Literal, TypedDict

import numpy as np
import numpy.typing as npt
import scipy.cluster.hierarchy as sch
from matplotlib import pyplot as plt
from matplotlib.figure import Figure
from scipy.signal.windows import gaussian

from scanomatic.data_processing.growth_phenotypes import Phenotypes


def get_plate_phenotype_in_array(
    phenotypes: np.ndarray,
    phenotype: Phenotypes = Phenotypes.GrowthVelocityVector,
) -> np.ndarray:

    data = phenotypes[..., phenotype.value]
    try:
        vector_length = max(v.size for v in data.ravel())
    except AttributeError:
        vector_length = 1

    arr = np.zeros(data.shape + (vector_length,), dtype=float)
    for coord in product(*tuple(
        range(dim_length) for dim_length in data.shape
    )):
        if vector_length > 1:
            arr[coord][:len(data[coord])] = data[coord]
        else:
            arr[coord] = data[coord]

    return arr


def get_linearized_positions(data: np.ndarray) -> np.ndarray:
    return np.lib.stride_tricks.as_strided(
        data,
        shape=(data.shape[0] * data.shape[1],) + data.shape[2:],
        strides=(data.strides[1],) + data.strides[2:],
    )


def _resolve_neighbours_gauss(data: np.ndarray) -> np.ndarray:
    gauss = gaussian(data.shape[0] * 2, 3)
    for coord in zip(*np.where(np.isfinite(data) == False)):  # noqa: E712
        data[coord] = np.ma.masked_invalid(
            data[
                :,
                coord[1]
            ] * gauss[data.shape[0] - coord[0]: gauss.shape[0] - coord[0]],
        ).mean()

    return data


def _blank_missing_data(data: np.ndarray) -> np.ndarray:
    data[:, np.where(np.isfinite(data).sum(axis=0) == 0)] = 0
    return data


def _prepare_data(data: np.ndarray, phenotype: Phenotypes) -> np.ndarray:
    if data.dtype == object:
        data = get_plate_phenotype_in_array(data, phenotype=phenotype)
    while data.ndim > 2:
        data = get_linearized_positions(data)
    return data


def get_pca_components(
    data: np.ndarray,
    resolve_nans_method: Callable[[np.ndarray], np.ndarray] = _resolve_neighbours_gauss,
    dims: int = 2,
    *,
    phenotype: Phenotypes = Phenotypes.GrowthVelocityVector,
) -> tuple[np.ndarray, ...]:
    M = _prepare_data(data, phenotype).T.copy()
    print((np.isfinite(M) == False).sum())  # noqa: E712
    M = _blank_missing_data(M)
    print((np.isfinite(M) == False).sum())  # noqa: E712
    M = resolve_nans_method(M)
    print((np.isfinite(M) == False).sum())  # noqa: E712
    _, s, Vt = np.linalg.svd(M, full_matrices=False)
    V = Vt.T
    return tuple(s[dim]**(1./2) * V[:, dim] for dim in range(dims))


DistanceMetric = Literal[
    'braycurtis', 'canberra', 'chebychev', 'chebyshev', 'cheby', 'cheb', 'ch',
    'cityblock', 'cblock', 'cb', 'c', 'correlation', 'co', 'cosine', 'cos',
    'dice', 'euclidean', 'euclid', 'eu', 'e', 'hamming', 'hamm', 'ha', 'h',
    'minkowski', 'mi', 'm', 'pnorm', 'jaccard', 'jacc', 'ja', 'j',
    'jensenshannon', 'js', 'mahalanobis', 'mahal', 'mah', 'rogerstanimoto',
    'russellrao', 'seuclidean', 'se', 's', 'sokalsneath', 'sqeuclidean',
    'sqe', 'sqeuclid', 'yule',
]


class DistanceOptions(TypedDict, total=False):
    out: npt.NDArray[np.float64] | None
    p: float
    w: npt.ArrayLike | None
    V: npt.ArrayLike | None
    VI: npt.ArrayLike | None


def plot_heatmap_dendrogram_and_cluster(
    data: np.ndarray,
    distance_measure: DistanceMetric = 'euclidean',
    linkage_method: str = 'single',
    distance_kwargs: DistanceOptions | None = None,
    dendrogram_kwargs: dict[str, object] = {'no_labels': True},
    cluster_kwargs: dict[str, object] = {'criterion': 'distance', 't': 0.9},
    *,
    phenotype: Phenotypes = Phenotypes.GrowthVelocityVector,
) -> tuple[Figure, tuple[np.ndarray]]:

    data = _prepare_data(data, phenotype)
    print(type(data), type(distance_measure))
    distance_kwargs = distance_kwargs.copy() if distance_kwargs is not None else DistanceOptions()
    if distance_measure == 'seuclidean' and distance_kwargs.get('V') is None:
        distance_kwargs['V'] = np.ma.masked_invalid(data).std(axis=0)

    distances = sch.distance.pdist(
        data,
        metric=distance_measure,
        **distance_kwargs,
    )

    fig = plt.figure()

    ax = fig.add_axes((0.09, 0.1, 0.4, 0.8))
    linkage = sch.linkage(distances, method=linkage_method)
    dendrogram = sch.dendrogram(linkage, ax=ax, orientation='right', **dendrogram_kwargs)
    ax.axis('off')

    heat_ax = fig.add_axes((0.5, 0.1, 0.4, 0.8))
    idx1 = dendrogram['leaves']
    clustered_data = data[idx1, :]
    im = heat_ax.matshow(
        clustered_data,
        aspect='auto',
        origin='lower',
        cmap=plt.get_cmap("YlGnBu"),
    )
    heat_ax.axis('off')

    axcolor = fig.add_axes((0.91, 0.1, 0.02, 0.8))
    plt.colorbar(im, cax=axcolor)
    return fig, (sch.fcluster(linkage, **cluster_kwargs),)


def plot_grouped_scatter_phenotypes(
    phenotype_x: np.ndarray,
    phenotype_y: np.ndarray,
    clustering: np.ndarray,
    marker: str = 'o',
    *,
    scalex: bool = True,
    scaley: bool = True,
    **kwargs: object,
) -> Figure:
    uniques = np.unique(clustering)
    cluster_sizes = {label: (clustering == label).sum() for label in uniques}
    unique_order = list(zip(*sorted(
        iter(cluster_sizes.items()),
        key=operator.itemgetter(1)
    )))[0][::-1]
    fig = plt.figure()
    ax = fig.gca()

    for label in unique_order:
        ax.plot(
            phenotype_x[clustering == label],
            phenotype_y[clustering == label],
            marker=marker,
            linestyle="None",
            scalex=scalex, scaley=scaley,
            **kwargs,
        )

    return fig
