"""Exact presentation-only quantity mappings for the current result config.

These identify meanings, not artwork availability. Domain SVGs are gated by
pilot review; the runtime asset registry must contain an ID before it is used.
Units, qualifiers, signs, and user-provided labels remain the caller's text.
"""

from types import MappingProxyType

RESULT_ICONS = MappingProxyType(
    {
        "Drifts": "result.story-drift",
        "Drifts_X": "result.story-drift",
        "Drifts_Y": "result.story-drift",
        "Accelerations": "result.story-acceleration",
        "Accelerations_X": "result.story-acceleration",
        "Accelerations_Y": "result.story-acceleration",
        "Forces": "result.story-shear",
        "Forces_X": "result.story-shear",
        "Forces_Y": "result.story-shear",
        "Displacements": "result.floor-displacement",
        "Displacements_X": "result.floor-displacement",
        "Displacements_Y": "result.floor-displacement",
        "WallShears": "result.wall-shear",
        "WallShears_V2": "result.wall-shear",
        "WallShears_V3": "result.wall-shear",
        "WallShearHinges": "result.wall-shear-hinge-displacement",
        "WallShearHinges_Displacement": "result.wall-shear-hinge-displacement",
        "QuadRotations": "result.quad-rotation",
        "QuadRotations_Pier": "result.quad-rotation",
        "ColumnShears": "result.column-shear",
        "ColumnShears_V2": "result.column-shear",
        "ColumnShears_V3": "result.column-shear",
        "ColumnAxials": "result.column-axial",
        "ColumnAxials_Min": "result.column-axial",
        "ColumnAxials_Max": "result.column-axial",
        "BraceAxials": "result.brace-axial",
        "BraceAxials_Min": "result.brace-axial",
        "BraceAxials_Max": "result.brace-axial",
        "BraceAxialHinges": "result.brace-axial-hinge-displacement",
        "BraceAxialHinges_Displacement": "result.brace-axial-hinge-displacement",
        "ColumnRotations": "result.column-rotation",
        "ColumnRotations_R2": "result.column-rotation",
        "ColumnRotations_R3": "result.column-rotation",
        "BeamRotations": "result.beam-rotation",
        "BeamRotations_R3Plastic": "result.beam-rotation",
        "SoilPressures_Min": "result.soil-pressure",
        "VerticalDisplacements_Min": "result.vertical-displacement",
        "JointReactions_Max": "result.joint-reaction",
        "JointReactions_Min": "result.joint-reaction",
        "JointDrifts": "result.joint-drift",
        "JointDrifts_X": "result.joint-drift",
        "JointDrifts_Y": "result.joint-drift",
        "JointDisplacements": "result.joint-displacement",
        "JointDisplacements_X": "result.joint-displacement",
        "JointDisplacements_Y": "result.joint-displacement",
        "JointDisplacements_Ux": "result.joint-displacement",
        "JointDisplacements_Uy": "result.joint-displacement",
        "JointDisplacements_Uz": "result.vertical-displacement",
        "JointAccelerations": "result.joint-acceleration",
        "JointAccelerations_X": "result.joint-acceleration",
        "JointAccelerations_Y": "result.joint-acceleration",
    }
)


def icon_id_for_result(result_key: str) -> str | None:
    """Return an exact configured meaning, or None for an unreviewed key."""
    return RESULT_ICONS.get(result_key)
