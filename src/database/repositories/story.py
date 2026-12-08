"""Story repositories for Story and story-level result operations."""

from typing import List, Optional
from sqlalchemy import and_

from ..models import Story, StoryDrift, StoryAcceleration, StoryForce, StoryDisplacement
from .base import BaseRepository


class StoryRepository(BaseRepository[Story]):
    """Repository for Story operations."""

    model = Story

    def create(
        self,
        project_id: int,
        name: str,
        elevation: Optional[float] = None,
        sort_order: Optional[int] = None,
    ) -> Story:
        return super().create(
            project_id=project_id,
            name=name,
            elevation=elevation,
            sort_order=sort_order,
        )

    def get_or_create(self, project_id: int, name: str, sort_order: Optional[int] = None) -> Story:
        """Get existing story or create new one.

        Note: sort_order is only set during initial creation. Once a story exists,
        its sort_order is preserved to maintain canonical ordering from the first sheet.
        This prevents later imports (e.g., Quad Rotations) from changing the display
        order of all result types.
        """
        story = (
            self.session.query(Story)
            .filter(and_(Story.project_id == project_id, Story.name == name))
            .first()
        )
        if not story:
            story = self.create(project_id, name, sort_order=sort_order)
        # Do NOT update sort_order if story already exists - preserve canonical order
        return story

    def get_by_project(self, project_id: int) -> List[Story]:
        """Get all stories for a project, ordered by sort_order (bottom to top).

        Returns stories in ascending sort_order (0=ground, increasing with height).
        This matches Excel source order where stories are listed bottom-to-top.
        """
        return (
            self.session.query(Story)
            .filter(Story.project_id == project_id)
            .order_by(Story.sort_order.asc())
            .all()
        )


class StoryDriftDataRepository(BaseRepository[StoryDrift]):
    model = StoryDrift

    def bulk_create(self, drifts: List[StoryDrift]):
        """Bulk insert drift records for better performance."""
        if not drifts:
            return
        self.session.bulk_save_objects(drifts)
        self.session.commit()


class StoryAccelerationDataRepository(BaseRepository[StoryAcceleration]):
    model = StoryAcceleration

    def bulk_create(self, accelerations: List[StoryAcceleration]):
        """Bulk insert acceleration records."""
        if not accelerations:
            return
        self.session.bulk_save_objects(accelerations)
        self.session.commit()


class StoryForceDataRepository(BaseRepository[StoryForce]):
    model = StoryForce

    def bulk_create(self, forces: List[StoryForce]):
        """Bulk insert force records."""
        if not forces:
            return
        self.session.bulk_save_objects(forces)
        self.session.commit()


class StoryDisplacementDataRepository(BaseRepository[StoryDisplacement]):
    model = StoryDisplacement

    def bulk_create(self, displacements: List[StoryDisplacement]):
        """Bulk insert displacement records."""
        if not displacements:
            return
        self.session.bulk_save_objects(displacements)
        self.session.commit()
