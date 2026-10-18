"""Joint-level result models: SoilPressure, VerticalDisplacement, JointDrift,
JointAcceleration, JointDisplacement."""

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    DateTime,
    ForeignKey,
    Index,
)
from sqlalchemy.orm import relationship
from datetime import datetime

from ..base import Base


class SoilPressure(Base):
    """Soil pressure results at foundation joints (joint-level minimum pressures).

    Data from 'Soil Pressures' sheet.
    Stores minimum soil pressure per unique shell element (foundation element).
    Each unique name represents a foundation element with multiple joints.
    """

    __tablename__ = "soil_pressures"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    result_set_id = Column(Integer, ForeignKey("result_sets.id"), nullable=True)
    result_category_id = Column(Integer, ForeignKey("result_categories.id"), nullable=True)
    load_case_id = Column(Integer, ForeignKey("load_cases.id"), nullable=False)

    # Foundation element identification
    shell_object = Column(String(50), nullable=False)  # Shell object name (e.g., "F27")
    unique_name = Column(String(50), nullable=False)  # Unique element ID (e.g., "72")

    # Soil pressure value (minimum across all joints for this element)
    min_pressure = Column(Float, nullable=False)  # kN/m2

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    project = relationship("Project")
    load_case = relationship("LoadCase")
    result_category = relationship("ResultCategory")

    # Indexes
    __table_args__ = (
        Index("ix_soilpressure_project_resultset", "project_id", "result_set_id"),
        Index("ix_soilpressure_loadcase", "load_case_id"),
        Index(
            "ix_soilpressure_unique",
            "project_id",
            "result_set_id",
            "unique_name",
            "load_case_id",
            unique=True,
        ),
    )

    def __repr__(self):
        return f"<SoilPressure(shell_obj='{self.shell_object}', unique='{self.unique_name}', case={self.load_case_id}, pressure={self.min_pressure})>"


class VerticalDisplacement(Base):
    """Vertical displacement results at foundation joints (joint-level min displacements).

    Data from 'Joint Displacements' sheet, filtered by joints specified in 'Fou' sheet.
    Stores minimum vertical (Uz) displacement per joint across Max/Min steps.
    Each unique name represents a specific joint at a foundation location.
    """

    __tablename__ = "vertical_displacements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    result_set_id = Column(Integer, ForeignKey("result_sets.id"), nullable=True)
    result_category_id = Column(Integer, ForeignKey("result_categories.id"), nullable=True)
    load_case_id = Column(Integer, ForeignKey("load_cases.id"), nullable=False)

    # Joint identification
    story = Column(String(20), nullable=False)  # Story name (e.g., "L10")
    label = Column(String(50), nullable=False)  # Joint label
    unique_name = Column(String(50), nullable=False)  # Unique joint ID (from Fou sheet)

    # Vertical displacement value (minimum Uz)
    min_displacement = Column(Float, nullable=False)  # mm

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    project = relationship("Project")
    load_case = relationship("LoadCase")
    result_category = relationship("ResultCategory")

    # Indexes
    __table_args__ = (
        Index("ix_vertdisp_project_resultset", "project_id", "result_set_id"),
        Index("ix_vertdisp_loadcase", "load_case_id"),
        Index(
            "ix_vertdisp_unique",
            "project_id",
            "result_set_id",
            "unique_name",
            "load_case_id",
            unique=True,
        ),
    )

    def __repr__(self):
        return f"<VerticalDisplacement(story='{self.story}', unique='{self.unique_name}', case={self.load_case_id}, disp={self.min_displacement})>"


class JointDrift(Base):
    """Joint drift results (maximum drift per joint across Max/Min step types).

    Data from 'Joint Drifts' sheet.
    Stores maximum drift for X, Y, and combined envelope per joint.
    """

    __tablename__ = "joint_drifts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    result_set_id = Column(Integer, ForeignKey("result_sets.id"), nullable=True)
    result_category_id = Column(Integer, ForeignKey("result_categories.id"), nullable=True)
    load_case_id = Column(Integer, ForeignKey("load_cases.id"), nullable=False)

    # Joint identification
    story = Column(String(20), nullable=False)  # Story name (e.g., "L07")
    label = Column(String(50), nullable=False)  # Joint label (e.g., "1")
    unique_name = Column(String(50), nullable=False)  # Unique joint ID (e.g., "1292")

    # Drift values (maximum absolute ratio, e.g., 0.0143)
    max_drift_x = Column(Float, nullable=False)
    max_drift_y = Column(Float, nullable=False)
    max_drift = Column(Float, nullable=False)

    # Displacement values (optional)
    disp_x = Column(Float, nullable=True)
    disp_y = Column(Float, nullable=True)

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    project = relationship("Project")
    load_case = relationship("LoadCase")
    result_category = relationship("ResultCategory")

    # Indexes
    __table_args__ = (
        Index("ix_jointdrift_project_resultset", "project_id", "result_set_id"),
        Index("ix_jointdrift_loadcase", "load_case_id"),
        Index(
            "ix_jointdrift_unique",
            "project_id",
            "result_set_id",
            "unique_name",
            "load_case_id",
            unique=True,
        ),
    )

    def __repr__(self):
        return f"<JointDrift(story='{self.story}', label='{self.label}', unique='{self.unique_name}', case={self.load_case_id}, max_drift={self.max_drift})>"


class JointAcceleration(Base):
    """Joint acceleration results (maximum absolute acceleration per joint, in g).

    Data from the 'Joint Accelerations - Absolute' sheet. ETABS reports the
    absolute acceleration in mm/sec2 on separate Max/Min step rows; the importer
    keeps the larger magnitude per direction and converts it to g, matching how
    the global diaphragm accelerations are stored.
    """

    __tablename__ = "joint_accelerations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    result_set_id = Column(Integer, ForeignKey("result_sets.id"), nullable=True)
    result_category_id = Column(Integer, ForeignKey("result_categories.id"), nullable=True)
    load_case_id = Column(Integer, ForeignKey("load_cases.id"), nullable=False)

    # Joint identification
    story = Column(String(20), nullable=False)  # Story name (e.g., "L10")
    label = Column(String(50), nullable=False)  # Joint label (e.g., "16")
    unique_name = Column(String(50), nullable=False)  # Unique joint ID (e.g., "95")

    # Acceleration values in g (maximum absolute across Max/Min step types)
    max_accel_x = Column(Float, nullable=False)
    max_accel_y = Column(Float, nullable=False)

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    project = relationship("Project")
    load_case = relationship("LoadCase")
    result_category = relationship("ResultCategory")

    # Indexes
    __table_args__ = (
        Index("ix_jointaccel_project_resultset", "project_id", "result_set_id"),
        Index("ix_jointaccel_loadcase", "load_case_id"),
        Index(
            "ix_jointaccel_unique",
            "project_id",
            "result_set_id",
            "unique_name",
            "load_case_id",
            unique=True,
        ),
    )

    def __repr__(self):
        return (
            f"<JointAcceleration(story='{self.story}', label='{self.label}', "
            f"unique='{self.unique_name}', case={self.load_case_id}, ax={self.max_accel_x})>"
        )


class JointDisplacement(Base):
    """Joint displacement results (maximum absolute translation per joint, in mm).

    Data from the 'Joint Displacements' sheet. ETABS reports Ux/Uy on separate
    Max/Min step rows; the importer keeps the larger magnitude per direction.

    Distinct from :class:`VerticalDisplacement`, which covers only the foundation
    joints listed on the 'Fou' sheet and only the vertical (Uz) component.
    """

    __tablename__ = "joint_displacements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    result_set_id = Column(Integer, ForeignKey("result_sets.id"), nullable=True)
    result_category_id = Column(Integer, ForeignKey("result_categories.id"), nullable=True)
    load_case_id = Column(Integer, ForeignKey("load_cases.id"), nullable=False)

    # Joint identification
    story = Column(String(20), nullable=False)  # Story name (e.g., "L07")
    label = Column(String(50), nullable=False)  # Joint label
    unique_name = Column(String(50), nullable=False)  # Unique joint ID

    # Displacement values in mm (maximum absolute across Max/Min step types)
    max_disp_x = Column(Float, nullable=False)
    max_disp_y = Column(Float, nullable=False)

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    project = relationship("Project")
    load_case = relationship("LoadCase")
    result_category = relationship("ResultCategory")

    # Indexes
    __table_args__ = (
        Index("ix_jointdisp_project_resultset", "project_id", "result_set_id"),
        Index("ix_jointdisp_loadcase", "load_case_id"),
        Index(
            "ix_jointdisp_unique",
            "project_id",
            "result_set_id",
            "unique_name",
            "load_case_id",
            unique=True,
        ),
    )

    def __repr__(self):
        return (
            f"<JointDisplacement(story='{self.story}', label='{self.label}', "
            f"unique='{self.unique_name}', case={self.load_case_id}, ux={self.max_disp_x})>"
        )
