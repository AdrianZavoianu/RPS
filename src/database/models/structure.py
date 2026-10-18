"""Structural element models: Element."""

from sqlalchemy import (
    Column,
    Integer,
    String,
    ForeignKey,
    Index,
)
from sqlalchemy.orm import relationship

from ..base import Base


class Element(Base):
    """Base table for structural elements (columns, beams, piers, etc.)."""

    __tablename__ = "elements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    element_type = Column(String(50), nullable=False)  # 'Wall', 'Column', 'Beam', 'Pier', 'Link'
    name = Column(String(100), nullable=False)
    unique_name = Column(String(100), nullable=True)  # From ETABS/SAP2000

    # Relationships
    wall_shears = relationship("WallShear", back_populates="element", cascade="all, delete-orphan")
    wall_shear_hinges = relationship(
        "WallShearHinge", back_populates="element", cascade="all, delete-orphan"
    )
    brace_axial_hinges = relationship(
        "BraceAxialHinge", back_populates="element", cascade="all, delete-orphan"
    )
    column_shears = relationship(
        "ColumnShear", back_populates="element", cascade="all, delete-orphan"
    )
    column_axials = relationship(
        "ColumnAxial", back_populates="element", cascade="all, delete-orphan"
    )
    brace_axials = relationship(
        "BraceAxial", back_populates="element", cascade="all, delete-orphan"
    )
    column_rotations = relationship(
        "ColumnRotation", back_populates="element", cascade="all, delete-orphan"
    )
    beam_rotations = relationship(
        "BeamRotation", back_populates="element", cascade="all, delete-orphan"
    )
    quad_rotations = relationship(
        "QuadRotation", back_populates="element", cascade="all, delete-orphan"
    )

    # Composite unique constraint
    __table_args__ = (
        Index("ix_project_element", "project_id", "element_type", "unique_name", unique=True),
    )

    def __repr__(self):
        return f"<Element(id={self.id}, type='{self.element_type}', name='{self.name}')>"
