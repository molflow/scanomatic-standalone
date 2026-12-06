import re
from collections.abc import Iterator, Sequence
from itertools import chain, product
from pathlib import Path
from typing import Optional

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import scipy.cluster.hierarchy as sch
from matplotlib import patches as mpatches
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.colors import Colormap
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from mpl_toolkits.axes_grid1 import make_axes_locatable
from scipy.ndimage import label

from scanomatic.data_processing.growth_phenotypes import Phenotypes
from scanomatic.data_processing.phases.features import (
    CurvePhasePhenotypes,
    get_phase_assignment_frequencies,
    get_variance_decomposition_by_phase,
)
from scanomatic.data_processing.phases.segmentation import (
    DEFAULT_THRESHOLDS,
    CurvePhases,
    Thresholds,
    ThresholdsDict,
    classifier_flat,
    get_barad_dur_towers,
    get_curve_classification_in_steps,
    get_data_needed_for_segmentation,
    get_linear_non_flat_extension_per_position,
)
from scanomatic.data_processing.phenotyper import Phenotyper
from scanomatic.generics.phenotype_filter import FilterArray
from scanomatic.io.logger import get_logger
from scanomatic.io.movie_writer import MovieWriter
from scanomatic.models.phases_models import SegmentationModel

_logger = get_logger("Phenotype Results QC")

PHASE_PLOTTING_COLORS = {

    CurvePhases.Multiple: "#5f3275",
    CurvePhases.Flat: "#f9e812",

    CurvePhases.Impulse: "#ea072c",
    CurvePhases.GrowthAcceleration: "#ea5207",
    CurvePhases.GrowthRetardation: "#c797c1",

    CurvePhases.Collapse: "#0fa8aa",
    CurvePhases.CollapseAcceleration: "#0f71aa",
    CurvePhases.CollapseRetardation: "#9d0faa",

    CurvePhases.UndeterminedNonFlat: "#111111",
    CurvePhases.UndeterminedNonLinear: "#777777",
    CurvePhases.Undetermined: "#ffffff",

    "raw": "#3f040d",
    "smooth": "#849b88",
    "derivative": "#849b88",
}


def _load_phenotyper(source: Phenotyper | str) -> Phenotyper:
    return Phenotyper.LoadFromState(source) if isinstance(source, str) else source


def _smoothed_plate(phenotyper: Phenotyper, plate: int) -> np.ndarray:
    data = phenotyper.smooth_growth_data
    if data is None or data[plate] is None:
        raise ValueError(f"No smoothed growth curves on plate {plate}")
    return data[plate]


def _figure_and_axes(fig: Figure | None, ax: Axes | None) -> tuple[Figure, Axes]:
    if ax is None:
        if fig is None:
            fig = plt.figure()
        ax = fig.gca()
    elif fig is None:
        fig = ax.get_figure(root=True)
        if fig is None:
            raise ValueError("The supplied axes do not belong to a figure")
    return fig, ax


def get_position_phenotypes(
    phenotypes: Phenotyper | str,
    plate: int,
    position_selection: tuple[int, int] | np.ndarray | None = None,
) -> dict[str, object]:
    phenotypes = _load_phenotyper(phenotypes)
    result = {}
    for phenotype in Phenotypes:
        plate_values = phenotypes.get_phenotype(phenotype)[plate]
        result[phenotype.name] = None if plate_values is None else plate_values[position_selection]
    return result


def _fill_masked_phenotypes(values: np.ndarray, nan_to_mean: bool) -> np.ndarray:
    """Fill a positions-by-phenotypes matrix before clustering."""
    if not isinstance(values, np.ma.MaskedArray):
        return values
    mask = np.ma.getmaskarray(values)
    data = np.asarray(values)
    if mask.any():
        data = data.copy()
        if nan_to_mean:
            for column, missing in zip(data.T, mask.T):
                if missing.any():
                    column[missing] = column[~missing].mean()
            print("\n**WARNING** Setting masked values to phenotype means\n")
        else:
            data[mask] = 0
            print("\n**WARNING** Setting masked values to 0\n")
    return data


def get_linkage_matrix(
    aligned_phases: np.ndarray,
    clust_method: str = 'single',
    clust_metric: str = 'euclidean',
    nan_to_mean: bool = True,
    drop_low_cov_phenotypes: float | None = 0.01,
) -> np.ndarray:
    if aligned_phases.ndim > 2:
        aligned_phases = aligned_phases.reshape(
            (np.prod(aligned_phases.shape[:-1]), ) + aligned_phases.shape[-1:]
        )

    if not np.isfinite(aligned_phases).all():
        aligned_phases = np.ma.masked_invalid(aligned_phases)

    aligned_phases = _fill_masked_phenotypes(aligned_phases, nan_to_mean)

    if drop_low_cov_phenotypes is not None:
        cov = aligned_phases.var(axis=0) / aligned_phases.mean(axis=0)
        aligned_phases = aligned_phases[:, cov >= drop_low_cov_phenotypes]

    return sch.linkage(
        aligned_phases,
        method=clust_method,
        metric=clust_metric,
    )


def plot_plate_clustered_heatmap(
    shape: tuple[int, int],
    c: np.ndarray,
    similarity_threshold: float = 0.25,
    cmap: Colormap = plt.get_cmap("jet"),
) -> Figure:
    z = sch.dendrogram(c, no_plot=True, color_threshold=similarity_threshold)
    plate = np.zeros(shape, dtype=float) * np.nan
    colors = tuple(np.unique(z["color_list"]))

    for color, ravel_pos in zip(z["color_list"], z["leaves"]):
        plate[np.unravel_index((ravel_pos, ), shape)] = colors.index(color)

    f = plt.figure("Experiment Clustering")
    ax = plt.gca()
    ax.set_title(
        "Similarity threshold {0}, {1} clusters".format(
            similarity_threshold,
            len(colors),
        ),
    )
    ax.imshow(plate, cmap=cmap, interpolation='nearest')
    return f


def plot_phase_correlation_dendrogram(
    aligned_phases: np.ndarray,
    phase_labels: Sequence[tuple[CurvePhases, Sequence[CurvePhasePhenotypes]]],
    clust_method: str = 'single',
    clust_metric: str = 'euclidean',
    cmap: Colormap = plt.get_cmap("jet"),
    vmax: Optional[float] = None,
    nan_to_mean: bool = True,
) -> Figure:

    print("Reshaping")
    if aligned_phases.ndim > 2:
        aligned_phases = aligned_phases.reshape(
            (np.prod(aligned_phases.shape[:-1]), ) + aligned_phases.shape[-1:]
        )

    print("Building key matrix")
    aligned_phases = aligned_phases.T
    phase_key = np.ones((aligned_phases.shape[0], 3), dtype=float)
    phase_key[:, 0] = tuple(
        chain(*((i,) * len(v[1]) for i, v in enumerate(phase_labels))),
    )
    phase_key[:, 1] = tuple(
        chain(*((v[0].value,) * len(v[1]) for i, v in enumerate(phase_labels))),
    )
    phase_key[:, 2] = tuple(
        chain(*((v2.value for v2 in v[1]) for i, v in enumerate(phase_labels))),
    )

    if vmax is None:
        vmax = phase_key.max()

    for i in range(phase_key.shape[1]):
        phase_key[:, i] *= vmax / phase_key[:, i].max()

    aligned_phases = _fill_masked_phenotypes(aligned_phases.T, nan_to_mean).T

    f = plt.figure("Phase Correlations")
    ax_low = 0.01
    ax_height = 0.85

    dend_ax = f.add_axes((0.05, ax_low, 0.4, ax_height))
    dend_ax.axis("off")
    print("Calculating linkage")
    linkage_mat = sch.linkage(
        aligned_phases,
        method=clust_method,
        metric=clust_metric,
    )
    print("Producing dendrogram")
    dendrogram = sch.dendrogram(
        linkage_mat,
        orientation='left',
        ax=dend_ax,
        no_labels=True,
    )

    dend_ax.set_xticks([])
    dend_ax.set_yticks([])
    dend_ax.set_title(
        "Similarity ({0}, {1}) of phases".format(
            clust_method,
            clust_metric,
        ),
        size='small'
    )

    idx1 = dendrogram['leaves']

    print("Plotting heatmap")
    heat_ax = f.add_axes((0.45, ax_low, 0.15, ax_height))
    heat_ax.matshow(
        phase_key[idx1, :],
        origin='lower',
        aspect='auto',
        cmap=cmap,
    )
    heat_ax.set_yticks([])
    heat_ax.set_xticks([0, 1, 2])
    heat_ax.set_xticklabels(
        ["Index", "Type", "Phenotype"],
        rotation=45,
        size='small',
        ha='left',
    )
    heat_ax.get_xaxis().set_tick_params(direction='out')
    heat_ax.xaxis.tick_top()
    heat_ax.spines['top'].set_visible(False)
    heat_ax.spines['left'].set_visible(False)
    heat_ax.spines['right'].set_visible(False)
    heat_ax.spines['bottom'].set_visible(False)
    print("Plotting legends")

    def proxy_line(color: tuple[float, float, float, float]) -> Line2D:
        return Line2D(
            [0],
            [0],
            linestyle='None',
            marker='s',
            mec='k',
            mew=0.5,
            mfc=color,
        )

    font_props = FontProperties()
    font_props.set_size('small')

    l_width = 0.34
    l_x = 0.64
    l_spacer = 0.03
    l1_height = 0.45
    l0_height = 0.09
    l2_height = 0.35

    label_space = 0.63

    loc = "lower left"

    f.legend(
        [
            proxy_line(cmap(i / len(phase_labels)))
            for i in range(len(phase_labels))
        ],
        ["" for _ in range(len(phase_labels))],
        title="Phase Index (0 - {0})".format(len(phase_labels) - 1),
        numpoints=1, markerscale=2, ncol=len(phase_labels),
        bbox_to_anchor=(l_x, ax_low, l_width, l0_height),
        bbox_transform=f.transFigure,
        prop=font_props,
        loc=loc,
        columnspacing=0.25,
        handlelength=0.4,
        borderpad=1.05,
        mode='expand',
    )

    f.legend(
        [
            proxy_line(cmap(p.value / len(CurvePhases)))
            for p in CurvePhases
        ],
        [re.sub(r'([a-z])([A-Z])', r'\1 \2', p.name) for p in CurvePhases],
        title="Phase Type",
        numpoints=1, markerscale=2,
        bbox_to_anchor=(
            l_x,
            ax_low + l0_height + l_spacer,
            l_width,
            l1_height,
        ),
        bbox_transform=f.transFigure,
        prop=font_props,
        loc=loc,
        labelspacing=label_space,
        mode='expand',
    )

    f.legend(
        [
            proxy_line(cmap(p.value / len(CurvePhasePhenotypes)))
            for p in CurvePhasePhenotypes
        ],
        [
            re.sub(r'([a-z])([A-Z])', r'\1 \2', p.name)
            for p in CurvePhasePhenotypes
        ],
        title="Phenotype",
        numpoints=1, markerscale=2,
        bbox_to_anchor=(
            l_x,
            ax_low + l0_height + l1_height + l_spacer * 2,
            l_width,
            l2_height,
        ),
        bbox_transform=f.transFigure,
        prop=font_props,
        loc=loc,
        labelspacing=label_space,
        mode='expand',
    )

    return f


def plot_plate_phase_assigment_frequencies(phenotypes: Phenotyper | str, plate: int) -> Figure:

    phenotypes = _load_phenotyper(phenotypes)
    data = get_phase_assignment_frequencies(phenotypes, plate)
    data = data / data.sum(axis=1)[..., np.newaxis].astype(float)
    cum_data = np.cumsum(data, axis=1)
    f = plt.figure()

    ax = f.add_subplot(2, 1, 1)
    for idx in range(cum_data.shape[-1]):
        ax.fill_between(
            phenotypes.times,
            cum_data[:, idx],
            0 if idx == 0 else cum_data[:, idx - 1],
            color=PHASE_PLOTTING_COLORS[CurvePhases(idx)],
            alpha=0.75,
            interpolate=True,
        )
        ax.plot(
            phenotypes.times,
            cum_data[:, idx],
            lw=2,
            label=CurvePhases(idx).name,
            color=PHASE_PLOTTING_COLORS[CurvePhases(idx)],
        )

    tax = ax.twinx()
    smooth = _smoothed_plate(phenotypes, plate)
    a, b, c = smooth.shape
    var = np.ma.masked_invalid(
        np.log2(smooth).reshape(a * b, c),
    ).var(axis=0)

    tax.plot(
        phenotypes.times,
        var,
        '--',
        color='k',
        lw=2.5,
        label="Population size variance",
    )

    ax.set_xlim(0, phenotypes.times.max())
    ax.set_ylim(0, 1)
    ax.set_xlabel("Time (h)")
    ax.set_ylabel("Frequency of classification")
    ax.set_title("Plate phase classifications {0}".format(plate + 1))

    tax.set_ylabel("Log2 Population Size Variance")

    ax2 = f.add_subplot(2, 2, 3)
    ax2.set_aspect(1)

    var_decomp = (data * var[..., np.newaxis]).sum(axis=0) / var.sum()
    ax2.pie(
        var_decomp,
        colors=tuple(
            PHASE_PLOTTING_COLORS[CurvePhases(idx)]
            for idx in range(var_decomp.size)
        ),
        labels=tuple(
            CurvePhases(idx).name.replace("Growth", "G ").replace(
                "Collapse",
                "C",
            )
            if var_decomp[idx] > 0.005 else ""
            for idx in range(var_decomp.size)
        ),
    )

    ax2.set_title("Total variance explained by phase type")

    ax3 = f.add_subplot(2, 2, 4)
    ax3.axis("off")
    ax3.legend(
        ax.lines + tax.lines,
        [str(line.get_label()) for line in ax.lines + tax.lines],
        loc="center",
        fontsize='small',
        numpoints=1,
    )

    f.tight_layout()

    return f


def plot_plate_phase_pop_size_variance_decomp(
    phenotypes: Phenotyper | str,
    plate: int,
    relative: bool = False,
    min_members: int = 0,
) -> Figure:

    # Prepare the data
    phenotypes = _load_phenotyper(phenotypes)
    log2_smooth = np.log2(_smoothed_plate(phenotypes, plate))
    phase_var = np.zeros(
        (
            max(phase.value for phase in CurvePhases) + 1,
            log2_smooth.shape[-1]
        ),
    )
    total_var = np.zeros((log2_smooth.shape[-1],))

    for id_time in range(log2_smooth.shape[-1]):
        time_data = get_variance_decomposition_by_phase(
            log2_smooth[..., id_time],
            phenotypes,
            plate,
            id_time,
            min_members=min_members,
        )
        for phase in time_data:
            if phase is None:
                total_var[id_time] = time_data[phase]
            elif phase.value >= 0 and np.isfinite(time_data[phase]):
                phase_var[phase.value, id_time] = time_data[phase]

    sum_phase_var = phase_var.sum(axis=0)
    phase_var = np.ma.masked_less_equal(phase_var, 0)
    phase_var.fill_value = 0
    # Plotting
    f = plt.figure()

    ax = f.add_subplot(1, 1, 1)
    cum_sum = np.zeros(sum_phase_var.shape, dtype=float)

    for idx, data in enumerate(phase_var):

        if not data.any():
            continue

        if relative:
            vals = data / sum_phase_var
            if cum_sum is not None:
                vals += cum_sum
        else:

            vals = data.copy()
            if cum_sum is not None:
                vals += cum_sum

        ax.fill_between(
            phenotypes.times,
            vals,
            cum_sum,
            where=vals.mask == np.False_,
            color=PHASE_PLOTTING_COLORS[CurvePhases(idx)],
            alpha=1,
            interpolate=True,
        )

        ax.plot(
            phenotypes.times,
            vals,
            's',
            ms=0.1,
            color=PHASE_PLOTTING_COLORS[CurvePhases(idx)],
            label=CurvePhases(idx).name,
        )

        cum_sum[...] = [
            c if np.ma.is_masked(m) else m for c, m in zip(cum_sum, vals)
        ]

    tax = ax.twinx()
    tax.plot(
        phenotypes.times,
        total_var,
        '--',
        color='k',
        lw=2.5,
        label="Total Pop-size",
    )

    ax.set_xlim(0, phenotypes.times.max())

    if relative:
        ax.set_ylim(0, 1)
        ax.set_ylabel("Fraction of variance by phase")

    else:
        ax.set_ylabel("Log2 Population Size Variance for curves in phase")
        ax.legend(
            ax.lines + tax.lines,
            [str(line.get_label()) for line in ax.lines + tax.lines],
            loc="upper right",
            fontsize='x-small',
            numpoints=1,
            ncol=2,
            markerscale=40,
        )

    ax.set_xlabel("Time (h)")
    ax.set_title(
        "Plate {0} phase variance decomposition by phase assignment".format(
            plate + 1,
        )
    )
    tax.set_ylabel("Log2 Population Size Variance")
    return f


def plot_plate_heatmap(
    phenotypes: Phenotyper | str,
    plate_index: int,
    measure: Phenotypes | None = None,
    use_common_value_axis: bool = True,
    vmin: Optional[float] = None,
    vmax: Optional[float] = None,
    show_color_bar: bool = True,
    horizontal_orientation: bool = True,
    cm: Colormap = plt.get_cmap("RdBu_r"),
    title_text: Optional[str] = None,
    hide_axis: bool = False,
    fig: Figure | None = None,
    save_target: Optional[str] = None,
    normalized: bool = False,
) -> Figure:
    phenotypes = _load_phenotyper(phenotypes)
    if measure is None:
        measure = Phenotypes.GenerationTime

    if fig is None:
        fig = plt.figure()

    cax = None

    if len(fig.axes):
        ax = fig.axes[0]
        if len(fig.axes) == 2:
            cax = fig.axes[1]
            cax.cla()
            fig.delaxes(cax)
            cax = None
        ax.cla()
    else:
        ax = fig.gca()

    if title_text is not None:
        ax.set_title(title_text)

    plates = phenotypes.get_phenotype(measure, normalized=normalized)
    values = plates[plate_index]
    if values is None:
        _logger.error(f"No {measure.name} data on plate {plate_index}")
        return fig
    try:
        plate_data = np.ma.masked_invalid(
            (values.masked() if isinstance(values, FilterArray) else np.ma.asarray(values)).astype(float)
        )
    except (TypeError, ValueError):
        _logger.error(f"The phenotype {measure} is not scalar and cannot be displayed as a heatmap")
        return fig

    if not horizontal_orientation:
        plate_data = plate_data.T
    if not plate_data.count():
        _logger.error("No finite data")
        return fig

    if vmin is None or vmax is None:
        low, high = float(plate_data.min()), float(plate_data.max())
        if use_common_value_axis:
            for plate in plates:
                if plate is None:
                    continue
                other = np.ma.masked_invalid(plate.masked() if isinstance(plate, FilterArray) else plate)
                if other.count():
                    low = min(low, float(other.min()))
                    high = max(high, float(other.max()))
        vmin = low if vmin is None else vmin
        vmax = high if vmax is None else vmax

    font = {
        'family': 'sans',
        'weight': 'normal',
        'size': 6,
    }

    matplotlib.rc('font', **font)

    ax.imshow(
        np.ma.getmaskarray(plate_data),
        vmin=0,
        vmax=2,
        interpolation="nearest",
        cmap=plt.get_cmap("Greys"),
    )
    im = ax.imshow(
        plate_data,
        vmin=vmin,
        vmax=vmax,
        interpolation="nearest",
        cmap=cm,
    )

    if show_color_bar:
        divider = make_axes_locatable(ax)
        if cax is None:
            cax = divider.append_axes("right", "5%", pad="3%")
        plt.colorbar(im, cax=cax)

    if hide_axis:
        ax.set_axis_off()

    if save_target is not None:
        fig.savefig(save_target)

    return fig


def plot_all_curves_and_smoothing(
    phenotyper_object: Phenotyper | str,
    id_plate: int,
    f: Figure | None = None,
    smoothing_label: str = "Smoothed",
    smoothing_color: Optional[str] = None,
    plot_raw: bool = True,
    set_title: bool = True,
    plot_from_pos: Optional[tuple[int, int]] = None,
    plot_to_pos: Optional[tuple[int, int]] = None,
) -> Figure:

    phenotyper_object = _load_phenotyper(phenotyper_object)
    if f is None:
        f = plt.figure("Plate {0} curves".format(id_plate + 1))

    f.clf()

    plate = _smoothed_plate(phenotyper_object, id_plate)
    if not plot_from_pos:
        plot_from_pos = (0, 0)
    if not plot_to_pos:
        plot_to_pos = plate.shape[:2]

    plate_shape = (
        plot_to_pos[0] - plot_from_pos[0],
        plot_to_pos[1] - plot_from_pos[1]
    )
    times = phenotyper_object.times
    if smoothing_color is None:
        smoothing_color = PHASE_PLOTTING_COLORS['smooth']

    for i, (id1, id2) in enumerate(product(
        list(range(plot_from_pos[0], plot_to_pos[0])),
        list(range(plot_from_pos[1], plot_to_pos[1])),
    )):
        ax = f.add_subplot(plate_shape[0], plate_shape[1], i + 1)
        if set_title:
            ax.set_title("({0}, {1})".format(id1, id2))
        if plot_raw:
            curve = phenotyper_object.raw_growth_data[id_plate][id1, id2]
            ax.semilogy(
                times,
                curve,
                '+',
                base=2,
                ms=2,
                label="Raw data",
                color=PHASE_PLOTTING_COLORS['raw'],
            )
        curve = plate[id1, id2]
        ax.semilogy(
            times,
            curve,
            base=2,
            label=smoothing_label,
            color=smoothing_color,
        )

        if i == 0:
            if ax.legend_:
                ax.legend_.remove()

            ax.legend(loc="lower right", fontsize='xx-small', numpoints=1)
        else:
            ax.set_xticklabels(["" for _ in ax.get_xticklabels()])

        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        ax.xaxis.set_ticks_position('bottom')
        ax.yaxis.set_ticks_position('left')

    if set_title:
        f.tight_layout(w_pad=0.01)
    else:
        f.tight_layout(h_pad=0.01, w_pad=0.01)

    return f


def plot_phases_all_curves(
    phenotyper_object: Phenotyper | str,
    id_plate: int,
    f: Figure | None = None,
    set_title: bool = False,
    plot_from_pos: Optional[tuple[int, int]] = None,
    plot_to_pos: Optional[tuple[int, int]] = None,
    plot_derivative: bool = False,
    hide_all_legends: bool = True,
) -> Figure:

    phenotyper_object = _load_phenotyper(phenotyper_object)
    if f is None:
        f = plt.figure("Plate {0} phases".format(id_plate + 1))
    else:
        f.clf()

    plate = _smoothed_plate(phenotyper_object, id_plate)
    if not plot_from_pos:
        plot_from_pos = (0, 0)
    if not plot_to_pos:
        plot_to_pos = plate.shape[:2]

    plate_shape = (
        plot_to_pos[0] - plot_from_pos[0],
        plot_to_pos[1] - plot_from_pos[1],
    )
    times = phenotyper_object.times

    for i, (id1, id2) in enumerate(product(
        list(range(plot_from_pos[0], plot_to_pos[0])),
        list(range(plot_from_pos[1], plot_to_pos[1])),
    )):

        ax = f.add_subplot(plate_shape[0], plate_shape[1], i + 1)

        if set_title:
            ax.set_title("({0}, {1})".format(id1, id2))

        print("Constructing plot {0}".format((id1, id2)))

        curve = plate[id1, id2]
        deriv = phenotyper_object.get_derivative(
            id_plate,
            (id1, id2),
        ) if plot_derivative else None
        phases = phenotyper_object.get_curve_phases(id_plate, id1, id2)
        if phases is None:
            phases = np.full(times.shape, CurvePhases.Undetermined.value, dtype=int)

        plot_phases_from_data(
            times,
            np.log2(curve),
            phases,
            ax=ax,
            f=f,
            colors=PHASE_PLOTTING_COLORS,
            deriv=deriv,
            plot_legend=False,
            set_labels=i == 0 and not hide_all_legends,
            layout=False,
        )

    if set_title:
        f.tight_layout(w_pad=0.01)
    else:
        f.tight_layout(h_pad=0.01, w_pad=0.01)

    return f


def plot_phases_legend(
    f: Figure | None = None,
    colors: Optional[dict[CurvePhases, str]] = None,
) -> Figure:
    if f is None:
        f = plt.figure("Phases legend")
    else:
        f.clf()
    ax = f.gca()

    legend = []
    for phase in CurvePhases:
        if phase is CurvePhases.Multiple:
            continue
        legend.append(mpatches.Patch(
            color=PHASE_PLOTTING_COLORS[phase] if colors is None else colors[phase],
            label=re.sub(r"([a-z])([A-Z])", r'\1 \2', phase.name),
        ))

    ax.legend(
        handles=legend,
        loc='center',
        fontsize='large',
        markerscale=0.66,
        ncol=2,
        bbox_to_anchor=(0., 0., 1., 1.),
        borderaxespad=0,
    )
    ax.axis("off")
    return f


def plot_barad_dur_plot(
    phenotyper_object: Phenotyper | str,
    plate: int,
    pos: tuple[int, int],
    plot_curve: bool = False,
    plot_final_phases: bool = False,
    f: Figure | None = None,
    ax: Axes | None = None,
) -> Figure:
    phenotyper_object = _load_phenotyper(phenotyper_object)
    f, ax = _figure_and_axes(f, ax)

    model = get_data_needed_for_segmentation(
        phenotyper_object,
        plate,
        pos,
        DEFAULT_THRESHOLDS,
    )
    ext_val, _ = get_linear_non_flat_extension_per_position(
        model,
        DEFAULT_THRESHOLDS,
    )
    if (
        model.phases is None or model.times is None
        or model.pos is None or model.log2_curve is None
    ):
        raise ValueError("The segmentation model is missing curve data")
    model.phases[classifier_flat(model)[1]] = CurvePhases.Flat.value

    flat_filt = model.phases == CurvePhases.Flat.value
    """:type: numpy.ndarray"""

    flat_parts, n_flats = label(flat_filt)

    non_flat_filt = model.phases != CurvePhases.Flat.value
    """:type: numpy.ndarray"""

    non_flat_parts, n_nonflats = label(non_flat_filt)
    towers, n_towers = get_barad_dur_towers(
        ext_val,
        non_flat_filt,
        DEFAULT_THRESHOLDS,
    )

    ax.set_xlabel("Time [h]")
    ax.set_ylabel(
        "Length of local linearity in number of indices"
    )
    ax.set_title(
        "Barad-dûr plot of plate {0} pos {1}".format(
            model.plate,
            model.pos,
        ),
    )
    legend_handles: list[Artist] = []
    legend_labels: list[str] = []

    def add_legend(artist: Artist | None, label: str) -> None:
        legend_handles.append(artist if artist is not None else mpatches.Patch(visible=False))
        legend_labels.append(label if artist is not None else f"{label} (missing)")

    line_out = None
    for i in range(1, n_flats + 1):
        line_out = ax.plot(
            phenotyper_object.times[flat_parts == i],
            ext_val[flat_parts == i],
            ':',
            color='r',
            label="Flat segment"
        )[0]

    add_legend(line_out, "Flat segment")

    line_in = None
    for i in range(1, n_nonflats + 1):
        line_in = ax.plot(
            phenotyper_object.times[non_flat_parts == i],
            ext_val[non_flat_parts == i],
            '-',
            color='k',
            label="Non-flat segment",
        )[0]

    add_legend(line_in, "Non-flat segment")

    final_phases = phenotyper_object.get_curve_phases(plate, *pos) if plot_final_phases else None
    if final_phases is not None:
        non_flat_linear = np.ma.filled(final_phases == CurvePhases.Impulse.value, False)

        phases, n_phases = label(non_flat_linear)
        line_phases = None
        for i in range(1, n_phases + 1):
            line_phases = ax.fill_between(
                model.times[phases == i],
                ext_val[phases == i],
                0,
                color='r',
                edgecolor='r',
                alpha=0.9,
                lw=0,
                label='Linear Phase(s)',
            )

        add_legend(line_phases, "Linear Phase(s)")

    tower_line = None
    if n_towers:
        # ground = ext_val[non_flat_filt].min()
        for i in range(1, n_towers + 1):
            tower_line = ax.fill_between(
                phenotyper_object.times[towers == i],
                ext_val[towers == i],
                0,
                color='k',
                edgecolor='k',
                alpha=0.9,
                lw=0,
                label='Tower(s)',
            )

    add_legend(tower_line, "Tower(s)")

    if plot_curve:
        tax = ax.twinx()
        line_curve = tax.plot(
            model.times,
            model.log2_curve,
            color='gray',
            lw=2,
            label='Growth curve',
        )[0]
        tax.set_ylabel("Population Size [Cells, log2]")
        add_legend(line_curve, "Growth curve")
        tax.spines['top'].set_visible(False)
        tax.spines['left'].set_visible(False)

    ax.legend(legend_handles, legend_labels, loc='lower right')

    ax.set_xlim((0, model.times.max()))

    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.xaxis.set_ticks_position('bottom')
    ax.yaxis.set_ticks_position('left')
    return f


def plot_curve_and_derivatives(
    phenotyper_object: Phenotyper | str,
    plate: int,
    pos: tuple[int, int],
    thresholds: ThresholdsDict = DEFAULT_THRESHOLDS,
    show_thresholds: bool = True,
    ax: Axes | None = None,
    f: Figure | None = None,
    *,
    fill_alpha: float = 0.35,
) -> Figure:
    """Plots a log2_curve and both its derivatives as calculated and
    smoothed by scanomatic during the phase sectioning.

    Args:
        phenotyper_object: A Phenotyper instance
        plate: the plate index
        pos: the position tuple on the plate
        thresholds: A thresholds dictionary
        show_thresholds: If include horizontal lines for applicable thresholds
        ax: Figure axes to plot in
        f: Figure (used if not ax supplied)

    Returns: A matplotlib figure

    """

    phenotyper_object = _load_phenotyper(phenotyper_object)
    model = get_data_needed_for_segmentation(
        phenotyper_object,
        plate,
        pos,
        thresholds,
    )
    return plot_curve_and_derivatives_from_model(
        model,
        thresholds,
        show_thresholds,
        f=f,
        ax=ax,
        fill_alpha=fill_alpha,
    )


def plot_curve_and_derivatives_from_model(
    model: SegmentationModel,
    thresholds: ThresholdsDict = DEFAULT_THRESHOLDS,
    show_thresholds: bool = False,
    f: Figure | None = None,
    ax: Axes | None = None,
    fill_alpha: float = 0.35,
) -> Figure:
    f, ax = _figure_and_axes(f, ax)

    thresholds_width = 1.5

    times = model.times
    if (times is None or model.log2_curve is None or model.dydt is None or model.d2yd2t is None
            or model.dydt_signs is None or model.d2yd2t_signs is None):
        raise ValueError("Plotting derivatives requires times, the growth curve, both derivatives and their signs")
    for val, color in zip((-1, 0, 1), ('r', 'k', 'g')):
        filt = model.d2yd2t_signs != val
        ax.plot(
            times,
            np.ma.masked_where(filt, model.d2yd2t),
            lw=2.5,
            color=color,
        )

    ax.set_ylabel("d2y/dt2 ", color='g')
    ax.fill_between(times, model.d2yd2t, 0, color='g', alpha=fill_alpha)

    if show_thresholds:

        t1 = model.d2yd2t.std() * thresholds[
            Thresholds.SecondDerivativeSigmaAsNotZero
        ]
        ax.axhline(-t1, linestyle='--', color='g', lw=thresholds_width)
        ax.axhline(t1, linestyle='--', color='g', lw=thresholds_width)

    ax2 = ax.twinx()
    for val, color in zip((-1, 0, 1), ('r', 'k', 'g')):
        filt = model.dydt_signs != val
        ax2.plot(
            times,
            np.ma.masked_where(filt, model.dydt),
            lw=2.5,
            color=color
        )

    ax2.fill_between(times, model.dydt, 0, color='r', alpha=fill_alpha)
    ax2.set_ylabel("dy/dt", color='r')

    if show_thresholds:
        t1 = thresholds[Thresholds.FlatlineSlopRequirement]
        ax2.axhline(t1, linestyle='--', color='r', lw=thresholds_width)
        ax2.axhline(-t1, linestyle='--', color='r', lw=thresholds_width)

    ax3 = ax.twinx()
    ax3.plot(times, model.log2_curve, color='k', lw=2)
    ax3.yaxis.labelpad = -40
    ax3.set_ylabel("Log2 cells")
    ax3.set_yticks(ax3.get_yticks()[1:-1])

    for tick in ax3.yaxis.get_major_ticks():
        tick.set_pad(-5)
        tick.label2.set_horizontalalignment('right')

    ax.set_xlabel("Hours")
    ax.set_title(
        "Curve {0} and its derviatives".format((model.plate, model.pos)),
    )
    """
    legend = ax.legend(
        [ax3.lines[0], ax2.lines[0], ax.lines[0]],
        ['growth', 'dy/dt', 'ddy/dt'],
        loc='lower right',
        bbox_to_anchor=(0.9, 0))

    legend.get_frame().set_facecolor('white')
    """
    f.tight_layout()
    return f


def load_phenotype_results_into_plates(
    file_name: str,
    phenotype_header: str = 'Generation Time',
) -> np.ndarray:

    data = pd.read_csv(file_name, sep='\t')
    plates = np.array(
        [None for _ in range(data.Plate.max() + 1)],
        dtype=object,
    )

    for plateIndex in data.Plate.unique():
        plate = data[data.Plate == plateIndex]
        if plate.any() is False:
            continue

        plates[plateIndex] = np.zeros(
            (plate.Row.max() + 1, plate.Column.max() + 1),
            dtype=float,
        ) * np.nan

        for _, dataRow in plate.iterrows():
            plates[plateIndex][dataRow.Row, dataRow.Column] = (
                dataRow[phenotype_header]
            )

    return plates


def animate_plate_over_time(
    save_target: str | Path,
    plate: np.ndarray,
    truncate_value_encoding: bool = False,
    index: int | None = None,
    fig: Figure | None = None,
    ax: Axes | None = None,
    fps: int = 3,
    cmap: Colormap | None = None,
) -> None:

    if index is None:
        index = 0

    masked_plate = np.ma.masked_invalid(plate).ravel()
    masked_plate = masked_plate[masked_plate.mask == np.False_]

    if truncate_value_encoding:
        fraction = 0.1
        argorder = masked_plate.argsort()

        vmin = masked_plate[argorder[np.round(argorder.size * fraction)]]
        vmax = masked_plate[
            argorder[np.round(argorder.size * (1 - fraction))]
        ]

    else:
        vmin = masked_plate.min()
        vmax = masked_plate.max()

    fig, ax = _figure_and_axes(fig, ax)

    @MovieWriter(save_target, fps=fps, fig=fig)
    def _animation() -> Iterator[None]:

        im = ax.imshow(
            plate[..., 0],
            interpolation="nearest",
            vmin=vmin,
            vmax=vmax,
            cmap=cmap,
        )
        index = 0
        while index < plate.shape[-1]:
            im.set_data(plate[..., index])
            ax.set_title("Time {0}".format(index))
            index += 1

            yield

    return _animation()


def plot_phases(
    phenotypes: Phenotyper | str,
    plate: int,
    position: tuple[int, int],
    segment_alpha: float = 1,
    f: Figure | None = None,
    ax: Axes | None = None,
    colors: dict[CurvePhases | str, str] | None = None,
    save_target: Optional[str] = None,
    loc: str = "lower right",
    plot_deriv: bool = False,
) -> Figure:
    f, ax = _figure_and_axes(f, ax)

    phenotypes = _load_phenotyper(phenotypes)

    model = get_data_needed_for_segmentation(
        phenotypes,
        plate,
        position,
        DEFAULT_THRESHOLDS,
    )
    model.phases = phenotypes.get_curve_phases(plate, position[0], position[1])

    plot_phases_from_model(
        model,
        ax=ax,
        colors=colors,
        segment_alpha=segment_alpha,
        loc=loc,
        plot_deriv=plot_deriv,
    )

    ax.set_title(
        "Curve phases for plate {0}, position ({1}, {2})".format(
            plate,
            *position,
        )
    )

    if save_target:
        f.savefig(save_target)

    return f


def plot_phases_from_model(
    model: SegmentationModel,
    ax: Axes | None = None,
    f: Figure | None = None,
    colors: dict[CurvePhases | str, str] | None = None,
    segment_alpha: float = 1,
    loc: str = "lower right",
    plot_deriv: bool = False,
) -> Figure:

    times = model.times
    phases = model.phases
    log2_curve = model.log2_curve
    if times is None or log2_curve is None or phases is None:
        raise ValueError("Plotting phases requires times, the growth curve and phase assignments")
    return plot_phases_from_data(
        times,
        log2_curve,
        phases,
        ax=ax,
        f=f,
        colors=colors,
        segment_alpha=segment_alpha,
        loc=loc,
        deriv=model.dydt if plot_deriv else None,
    )


def plot_phases_from_data(
    times: np.ndarray,
    log2_curve: np.ndarray,
    phases: np.ndarray,
    ax: Axes | None = None,
    f: Figure | None = None,
    colors: dict[CurvePhases | str, str] | None = None,
    segment_alpha: float = 1,
    loc: str = "lower right",
    deriv: np.ndarray | None = None,
    plot_legend: bool = True,
    set_labels: bool = True,
    layout: bool = True,
) -> Figure:
    f, ax = _figure_and_axes(f, ax)

    if colors is None:
        colors = PHASE_PLOTTING_COLORS

    legend = {}

    for phase in CurvePhases:
        if phase == CurvePhases.Undetermined:
            continue

        labels, label_count = label(phases == phase.value)
        for id_label in range(1, label_count + 1):
            positions = np.where(labels == id_label)[0]
            left = positions[0]
            right = positions[-1]
            left = np.linspace(times[max(left - 1, 0)], times[left], 3)[1]
            right = np.linspace(
                times[min(log2_curve.size - 1, right + 1)],
                times[right],
                3,
            )[1]
            span = ax.axvspan(
                left,
                right,
                color=colors[phase],
                alpha=segment_alpha,
                label=phase.name,
            )
            if phase not in legend:
                legend[phase] = span

    ax.plot(times, log2_curve, "-", color=colors["smooth"], lw=2)
    if deriv is not None:

        if times.size > deriv.size:
            delta = times.size - deriv.size
            assert (
                delta % 2 == 0
            ), "The derivative to times offset is not multiple of 2"
            delta //= 2
            deriv_times = times[delta:-delta]
        else:
            deriv_times = times

        tax = ax.twinx()
        tax.plot(deriv_times, deriv, "--", color=colors["derivative"], lw=2)
        if set_labels:
            tax.set_ylabel("dY/dt used for phases")
        else:
            tax.set_yticks([])

    ax.set_xlim(xmin=times[0], xmax=times[-1])
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.xaxis.set_ticks_position('bottom')
    ax.yaxis.set_ticks_position('left')

    if set_labels:
        ax.set_xlabel("Time [h]")
        ax.set_ylabel("Pop Size [Cells, log2]")
    else:
        ax.set_xticklabels(["" for _ in ax.get_xticklabels()])
        ax.set_yticklabels(["" for _ in ax.get_yticklabels()])

    if plot_legend and legend:
        ax.legend(loc=loc, handles=list(legend.values()))

    if layout:
        f.subplots_adjust(hspace=0.3, wspace=0.15, top=0.95)

    return f


def plot_phase_segmentation_in_steps(
    phenotyper: Phenotyper,
    plate: int,
    position: tuple[int, int],
    plot_deriv: bool = True,
    *,
    f: Figure | None = None,
    colors: dict[CurvePhases | str, str] | None = None,
    segment_alpha: float = 1,
    loc: str = "lower right",
    layout: bool = True,
) -> Figure:
    steps, model = get_curve_classification_in_steps(
        phenotyper,
        plate,
        position,
    )
    plots = len(steps)

    if model.times is None or model.log2_curve is None:
        raise ValueError("Plotting segmentation steps requires times and the growth curve")
    if colors is None:
        colors = PHASE_PLOTTING_COLORS
    if f is not None:
        f.clf()
    else:
        f = plt.figure(
            "curve_{0}_{1}_{2}_segmentation_steps".format(plate, *position),
        )

    legend_space = 2
    cols = int(np.ceil(np.sqrt(plots + legend_space)))
    rows = int(np.ceil((plots + legend_space) / cols))

    for i in range(plots):
        ax = f.add_subplot(rows, cols, i + 1)
        ax.set_title("Step {0}".format(i))
        plot_phases_from_data(
            model.times,
            model.log2_curve,
            steps[i],
            ax=ax,
            f=f,
            deriv=model.dydt if plot_deriv else None,
            plot_legend=False,
            set_labels=i == 0,
            colors=colors,
            segment_alpha=segment_alpha,
            loc=loc,
            layout=layout,
        )

    ax = f.add_subplot(rows, cols, plots + 1)
    ax.axis("off")

    legend = []
    for phase in CurvePhases:
        if phase is CurvePhases.Multiple:
            continue

        legend.append(mpatches.Patch(
            color=colors[phase],
            label=re.sub(r'([a-z])([A-Z])', r'\1 \2', phase.name),
        ))

    plt.legend(
        handles=legend,
        loc='center',
        fontsize='small',
        markerscale=0.66,
        ncol=2,
        bbox_to_anchor=(0., 0., 2., 1.),
        borderaxespad=0,
    )

    f.tight_layout(h_pad=0.01, w_pad=0.01)

    return f
