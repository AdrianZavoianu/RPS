import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.base import Base
import database.models as models  # registers models with Base
from processing.foundation_importer import FoundationImporter


class StubParser:
    def get_soil_pressures(self):
        df = pd.DataFrame(
            [
                {
                    "Output Case": "LC1",
                    "Shell Object": "F1",
                    "Unique Name": "F1",
                    "Soil Pressure": -12.3,
                }
            ]
        )
        return df, ["LC1"], ["F1"]

    def get_vertical_displacements(self, foundation_joints=None):
        df = pd.DataFrame(
            [
                {
                    "Output Case": "LC1",
                    "Story": "BASE",
                    "Label": "J1",
                    "Unique Name": "J1",
                    "Min Uz": -0.45,
                }
            ]
        )
        return df, ["LC1"], ["J1"]


def test_foundation_importer_creates_joint_results_and_reuses_context():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()

    project = models.Project(name="P1")
    session.add(project)
    session.commit()

    result_set = models.ResultSet(project_id=project.id, name="DES")
    session.add(result_set)
    session.commit()

    importer = FoundationImporter(
        session=session,
        parser=StubParser(),
        project_id=project.id,
        result_set_id=result_set.id,
    )

    stats_sp = importer.import_soil_pressures()
    stats_vd = importer.import_vertical_displacements()

    assert stats_sp["soil_pressures"] == 1
    assert stats_vd["vertical_displacements"] == 1

    assert session.query(models.SoilPressure).count() == 1
    assert session.query(models.VerticalDisplacement).count() == 1
    # Load cases should be reused across imports
    assert session.query(models.LoadCase).count() == 1
    # Joint result category created once and reused
    assert (
        session.query(models.ResultCategory)
        .filter_by(result_set_id=result_set.id, category_type="Joints")
        .count()
        == 1
    )

    session.close()


class TwoCaseParser:
    """Soil pressures for LC1 and LC2."""

    def get_soil_pressures(self):
        df = pd.DataFrame(
            [
                {"Output Case": case, "Shell Object": "F1", "Unique Name": "F1", "Soil Pressure": p}
                for case, p in (("LC1", -12.3), ("LC2", -8.1))
            ]
        )
        return df, ["LC1", "LC2"], ["F1"]


def _soil_pressure_cases(allowed_load_cases):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        project = models.Project(name="P1")
        session.add(project)
        session.flush()
        result_set = models.ResultSet(project_id=project.id, name="DES")
        session.add(result_set)
        session.flush()
        FoundationImporter(
            session=session,
            parser=TwoCaseParser(),
            project_id=project.id,
            result_set_id=result_set.id,
            allowed_load_cases=allowed_load_cases,
        ).import_soil_pressures()
        return sorted(
            case
            for (case,) in session.query(models.LoadCase.name)
            .join(models.SoilPressure, models.SoilPressure.load_case_id == models.LoadCase.id)
            .all()
        )


def test_allowed_load_cases_limit_the_import():
    assert _soil_pressure_cases(None) == ["LC1", "LC2"]
    assert _soil_pressure_cases({"LC2"}) == ["LC2"]
    # An empty selection imports nothing; it never means "no filter"
    assert _soil_pressure_cases(set()) == []
