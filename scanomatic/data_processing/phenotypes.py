from __future__ import annotations

from collections.abc import Collection
from enum import Enum
from itertools import chain
from typing import Union, overload

from scanomatic.data_processing.phases.features import (
    CurvePhaseMetaPhenotypes,
    VectorPhenotypes,
)

from .growth_phenotypes import Phenotypes

Phenotype = Phenotypes | CurvePhaseMetaPhenotypes | VectorPhenotypes


class PhenotypeDataType(Enum):
    """The enum contains two types of phenotype classifications.

    There are three that deal with data-source/type `Scalar`, `Vector`,
    `Phases`.
    There are three that deal with stage `Trusted`, `UnderDevelopment`,
    `Other`.

    _NOTE_: A stage will always include the more trusted stages phenotypes too.
    So to see what phenotypes are actually under development one needs to do:
    ```
        set(PhenotypeDataType.UnderDevelopment).difference(
            PhenotypeDataTypes.Trusted
        )
    ```

    To test if a phenotype is of a certain type you do:
    ```
        set(PhenotypeDataType.UnderDevelopment()).difference(
            PhenotypeDataType.Trusted()
        )
    ```.

    Attributes:
        PhenotypeDataType.Scalar: The phenotype is scalar, this is the default
            expectation
        PhenotypeDataType.Vector: These are the phenotype that are entire
            vectors.
            [
                `VectorPhenotypes.PhasesPhenotypes`,
                `VectorPhenotypes.PhasesClassification`,
                `Phenotypes.GrowthVelocityVector`,
            ]
        PhenotypeDataType.Phases: The two vector phenotypes above that clearly
            deals with phases.
        PhenotypeDataType.Trusted: Phenotypes that have been verified and are
            unlikely to change.
        PhenotypeDataType.UnderDevelopment: Phenotypes that are very likely to
            change and may include bugs and errors.
        PhenotypeDataType.Other: Typically disused or discarded phenotypes.
        PhenotypeDataType.All: All growth phenotypes.

    Methods:
        classify: List the types that a phenotype fulfills.

    """
    Scalar = 0
    Vector = 1
    Phases = 2

    Trusted = 10
    UnderDevelopment = 11
    Other = 12
    All = 100

    @overload
    def __call__(self, phenotype: None = None) -> Collection[Phenotype]: ...

    @overload
    def __call__(self, phenotype: Phenotype) -> bool: ...

    def __call__(self, phenotype: Phenotype | None = None) -> bool | Collection[Phenotype]:
        _vectors = (
            VectorPhenotypes.PhasesClassifications,
            VectorPhenotypes.PhasesPhenotypes,
            Phenotypes.GrowthVelocityVector,
        )

        _phases = (
            VectorPhenotypes.PhasesClassifications,
            VectorPhenotypes.PhasesPhenotypes,
        )

        _trusted = (
            Phenotypes.GenerationTime,
            Phenotypes.ChapmanRichardsFit,
            Phenotypes.ChapmanRichardsParam1,
            Phenotypes.ChapmanRichardsParam2,
            Phenotypes.ChapmanRichardsParam3,
            Phenotypes.ChapmanRichardsParam4,
            Phenotypes.ChapmanRichardsParamXtra,
            Phenotypes.ColonySize48h,
            Phenotypes.InitialValue,
            Phenotypes.ExperimentBaseLine,
            Phenotypes.ExperimentGrowthYield,
            Phenotypes.ExperimentPopulationDoublings,
            Phenotypes.GenerationTimeWhen,
            Phenotypes.ExperimentEndAverage,
            Phenotypes.GenerationTimeStErrOfEstimate,
            VectorPhenotypes.PhasesPhenotypes,
            VectorPhenotypes.PhasesClassifications,
        )

        _under_development = (
            Phenotypes.GenerationTimePopulationSize,
            Phenotypes.GrowthLag,
            Phenotypes.Monotonicity,
            Phenotypes.ExperimentLowPoint,
            Phenotypes.ExperimentLowPointWhen,
            Phenotypes.ResidualGrowth,
            Phenotypes.ResidualGrowthAsPopulationDoublings,
            CurvePhaseMetaPhenotypes.MajorImpulseYieldContribution,
            CurvePhaseMetaPhenotypes.MajorImpulseAveragePopulationDoublingTime,
            CurvePhaseMetaPhenotypes.FirstMinorImpulseYieldContribution,
            CurvePhaseMetaPhenotypes.FirstMinorImpulseAveragePopulationDoublingTime,  # noqa: E501
            CurvePhaseMetaPhenotypes.InitialLag,
            CurvePhaseMetaPhenotypes.InitialLagAlternativeModel,
            CurvePhaseMetaPhenotypes.InitialAccelerationAsymptoteAngle,
            CurvePhaseMetaPhenotypes.FinalRetardationAsymptoteAngle,
            CurvePhaseMetaPhenotypes.InitialAccelerationAsymptoteIntersect,
            CurvePhaseMetaPhenotypes.FinalRetardationAsymptoteIntersect,
            CurvePhaseMetaPhenotypes.Modalities,
            CurvePhaseMetaPhenotypes.ModalitiesAlternativeModel,
            CurvePhaseMetaPhenotypes.Collapses,
            CurvePhaseMetaPhenotypes.MajorImpulseFlankAsymmetry,
            CurvePhaseMetaPhenotypes.TimeBeforeMajorGrowth,
        )

        if self is PhenotypeDataType.Scalar:
            if phenotype is None:
                return tuple(p for p in Phenotypes if p not in _vectors)

            return phenotype not in _vectors

        elif self is PhenotypeDataType.Vector:
            if phenotype is None:
                return _vectors

            return phenotype in _vectors

        elif self is PhenotypeDataType.Phases:
            if phenotype is None:
                return _phases
            return phenotype in _phases

        elif self is PhenotypeDataType.Trusted:
            if phenotype is None:
                return _trusted

            return phenotype in _trusted

        elif self is PhenotypeDataType.UnderDevelopment:
            if phenotype is None:
                return set(chain(_under_development, _trusted))

            return (
                phenotype in _trusted
                or phenotype in set(chain(_under_development, _trusted))
            )

        elif self is PhenotypeDataType.Other:
            if phenotype is None:
                return tuple(
                    p for p in Phenotypes
                    if p not in _trusted and p not in _under_development
                )
            return (
                phenotype not in _trusted
                and phenotype not in _under_development
            )

        elif self is PhenotypeDataType.All:
            if phenotype is None:
                return tuple(
                    p for p in chain(
                        Phenotypes,
                        VectorPhenotypes,
                        CurvePhaseMetaPhenotypes,
                    )
                )

            for phenotype_class in (Phenotypes, VectorPhenotypes, CurvePhaseMetaPhenotypes):
                try:
                    if phenotype in phenotype_class or phenotype_class[phenotype]:
                        return True
                except KeyError:
                    continue
            return False

        raise ValueError(f"Unknown phenotype category: {self}")

    @classmethod
    def classify(cls, phenotype: Phenotype) -> tuple[PhenotypeDataType, ...]:
        return tuple(t for t in cls if t(phenotype))


def infer_phenotype_from_name(name: str) -> Phenotype:
    for phenotype_class in (
        Phenotypes,
        CurvePhaseMetaPhenotypes,
        VectorPhenotypes,
    ):
        try:
            return phenotype_class[name]
        except KeyError:
            pass
    raise ValueError("Supplied name '{0}' not a known phenotype".format(name))


def get_sort_order(phenotype: Phenotype) -> int:
    """
    :param phenotype: the phenotype name
    """
    # TODO: Add more inverse exceptions
    if phenotype in (Phenotypes.ExperimentGrowthYield,):
        return -1
    return 1


def get_phenotype(
    name: str,
) -> Union[Phenotypes, CurvePhaseMetaPhenotypes, VectorPhenotypes]:
    try:
        return Phenotypes[name]
    except KeyError:
        pass
    try:
        return CurvePhaseMetaPhenotypes[name]
    except KeyError:
        pass
    try:
        return VectorPhenotypes[name]
    except KeyError:
        pass
    raise KeyError("Unknown phenotype {0}".format(name))
