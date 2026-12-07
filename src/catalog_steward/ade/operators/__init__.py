"""Task operators: one per hygiene-contract issue type, plus clean controls."""

from __future__ import annotations

from catalog_steward.ade.operators.base import CLEAN, FAMILIES, MODES, Candidate, Operator, ProjectState, TaskSpec
from catalog_steward.ade.operators.clean import CleanControl
from catalog_steward.ade.operators.grain import GrainOrJoinDrift
from catalog_steward.ade.operators.lifecycle import LifecycleDrift
from catalog_steward.ade.operators.missing_metadata import MissingRequiredMetadata
from catalog_steward.ade.operators.reliability import UnsupportedReliabilityClaim
from catalog_steward.ade.operators.sql_drift import SqlMetadataDrift

OPERATORS: tuple[type[Operator], ...] = (MissingRequiredMetadata, SqlMetadataDrift, GrainOrJoinDrift,
                                         UnsupportedReliabilityClaim, LifecycleDrift, CleanControl)


def operators_for(state: ProjectState) -> list[Operator]:
    return [cls(state) for cls in OPERATORS]


__all__ = ["CLEAN", "FAMILIES", "MODES", "Candidate", "Operator", "OPERATORS", "ProjectState", "TaskSpec",
           "operators_for"]
