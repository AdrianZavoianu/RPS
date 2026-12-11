"""Tests for ResultsTreeBrowser and its decomposed modules.

These tests verify that the tree browser correctly builds tree structures
for NLTHA, Pushover, and Comparison results.
"""

from unittest.mock import MagicMock


class MockResultSet:
    """Mock ResultSet for testing."""

    def __init__(self, id: int, name: str, analysis_type: str = "NLTHA"):
        self.id = id
        self.name = name
        self.analysis_type = analysis_type


class MockElement:
    """Mock Element for testing."""

    def __init__(self, id: int, name: str, element_type: str):
        self.id = id
        self.name = name
        self.element_type = element_type


class MockComparisonSet:
    """Mock ComparisonSet for testing."""

    def __init__(self, id: int, name: str, result_set_ids: list, result_types: list):
        self.id = id
        self.name = name
        self.result_set_ids = result_set_ids
        self.result_types = result_types


class MockPushoverCase:
    """Mock PushoverCase for testing."""

    def __init__(self, id: int, case_name: str, direction: str):
        self.id = id
        self.case_name = case_name
        self.name = case_name  # Alias for compatibility
        self.direction = direction


class TestNlthaBuilders:
    """Tests for NLTHA section builders."""

    def test_add_result_set_creates_tree_structure(self):
        """Test that add_result_set creates proper tree hierarchy."""
        from gui.tree_browser import nltha_builders
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        # Need QApplication for Qt widgets
        QApplication.instance() or QApplication([])

        parent = QTreeWidgetItem()
        result_set = MockResultSet(1, "DES")

        # Create mock browser with required attributes
        browser = MagicMock()
        browser.elements = [
            MockElement(1, "P1", "Wall"),
            MockElement(2, "C1", "Column"),
        ]
        browser._has_data_for = MagicMock(return_value=True)

        nltha_builders.add_result_set(browser, parent, result_set)

        # Should have created a child item for the result set
        assert parent.childCount() == 1
        result_set_item = parent.child(0)
        assert "DES" in result_set_item.text(0)

    def test_add_drifts_section_creates_directions(self):
        """Test that drifts section includes X and Y directions."""
        from gui.tree_browser import nltha_builders
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])

        parent = QTreeWidgetItem()

        # Create mock browser (not used by add_drifts_section but needed for signature)
        browser = MagicMock()

        nltha_builders.add_drifts_section(browser, parent, result_set_id=1)

        # Should have created drifts item with X, Y directions and Max/Min
        assert parent.childCount() == 1
        drifts_item = parent.child(0)
        assert "Drifts" in drifts_item.text(0)
        # Children: X Direction, Y Direction, Max/Min Drifts
        assert drifts_item.childCount() >= 2

    def test_wall_shear_hinges_have_all_and_per_wall_views(self):
        """Wall shear hinges appear separately from quad and beam rotations."""
        from gui.tree_browser import nltha_builders
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])
        parent = QTreeWidgetItem()
        browser = MagicMock()
        browser.elements = [MockElement(12, "W12", "Wall")]
        browser._has_data_for.side_effect = (
            lambda _result_set_id, result_type: result_type == "WallShearHinges"
        )

        nltha_builders.add_walls_section(browser, parent, result_set_id=1)

        assert parent.childCount() == 1
        walls = parent.child(0)
        assert walls.text(0).strip() == "Walls"
        assert walls.childCount() == 1
        hinges = walls.child(0)
        assert "Wall Shear Hinges" in hinges.text(0)
        assert "All Displacements" in hinges.child(0).text(0)
        assert "W12" in hinges.child(1).text(0)
        assert "Displacement" in hinges.child(1).child(0).text(0)
        assert "Max/Min" in hinges.child(1).child(1).text(0)

    def test_brace_axial_hinges_have_all_and_per_brace_views(self, qt_app):
        """Brace U1 hinges remain separate from brace axial-force results."""
        from gui.tree_browser import nltha_builders
        from PyQt6.QtWidgets import QTreeWidgetItem

        parent = QTreeWidgetItem()
        browser = MagicMock()
        browser.elements = [MockElement(22, "D2", "Brace")]
        browser._has_data_for.side_effect = (
            lambda _result_set_id, result_type: result_type == "BraceAxialHinges"
        )

        nltha_builders.add_braces_section(browser, parent, result_set_id=1)

        assert parent.childCount() == 1
        braces = parent.child(0)
        assert braces.text(0).strip() == "Braces"
        assert braces.childCount() == 1
        hinges = braces.child(0)
        assert "Axial Hinges" in hinges.text(0)
        assert "All Displacements" in hinges.child(0).text(0)
        assert "D2" in hinges.child(1).text(0)
        assert "Displacement" in hinges.child(1).child(0).text(0)
        assert "Max/Min" in hinges.child(1).child(1).text(0)


class TestPushoverBuilders:
    """Tests for Pushover section builders."""

    def test_add_pushover_result_set_creates_curves_section(self):
        """Test that pushover result set includes Curves section."""
        from gui.tree_browser import pushover_builders
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])

        parent = QTreeWidgetItem()
        result_set = MockResultSet(1, "Push_DES", "Pushover")

        # Create mock browser with required attributes
        browser = MagicMock()
        browser.elements = []
        browser.pushover_cases = {
            1: [
                MockPushoverCase(1, "Push_X+", "X"),
                MockPushoverCase(2, "Push_Y+", "Y"),
            ]
        }
        browser._has_data_for = MagicMock(return_value=True)

        pushover_builders.add_pushover_result_set(browser, parent, result_set)

        # Should have created a child item
        assert parent.childCount() == 1
        result_set_item = parent.child(0)
        assert "Push_DES" in result_set_item.text(0)


def _everything(comparison_set):
    """Availability in which every member result set has every stored type."""
    return {rs_id: set(comparison_set.result_types) for rs_id in comparison_set.result_set_ids}


class TestComparisonBuilders:
    """Tests for Comparison section builders."""

    def test_add_comparison_set_creates_global_section(self):
        """Test that comparison set includes Global results when present."""
        from gui.tree_browser import comparison_builders
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])

        parent = QTreeWidgetItem()
        comparison_set = MockComparisonSet(
            id=1, name="COM1", result_set_ids=[1, 2], result_types=["Drifts", "Forces"]
        )
        elements = []

        comparison_builders.add_comparison_set(parent, comparison_set, elements)

        # Should have created a comparison set item
        assert parent.childCount() == 1
        comp_item = parent.child(0)
        assert "COM1" in comp_item.text(0)

    def test_add_comparison_set_includes_joints_when_present(self):
        """Test that comparison set includes Joints section for foundation results."""
        from gui.tree_browser import comparison_builders
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])

        parent = QTreeWidgetItem()
        comparison_set = MockComparisonSet(
            id=1,
            name="COM2",
            result_set_ids=[1, 2],
            result_types=["SoilPressures", "VerticalDisplacements"],
        )
        elements = []

        comparison_builders.add_comparison_set(
            parent, comparison_set, elements, _everything(comparison_set)
        )

        # Should have created a comparison set item with Joints section
        assert parent.childCount() == 1
        comp_item = parent.child(0)

        # Find Joints section
        has_joints = False
        for i in range(comp_item.childCount()):
            child = comp_item.child(i)
            if "Joints" in child.text(0):
                has_joints = True
                break
        assert has_joints, "Joints section should be present for foundation results"

    def test_wall_hinges_and_joint_reactions_build_comparison_views(self):
        """Both new families expose every requested comparison entry."""
        from gui.tree_browser import comparison_builders
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])
        parent = QTreeWidgetItem()
        comparison_set = MockComparisonSet(
            id=1,
            name="COM-HINGES",
            result_set_ids=[1, 2],
            result_types=["WallShearHinges", "JointReactions"],
        )

        comparison_builders.add_comparison_set(
            parent,
            comparison_set,
            [MockElement(12, "W12", "Wall")],
            _everything(comparison_set),
        )

        comparison_item = parent.child(0)
        sections = {
            comparison_item.child(index).text(0): comparison_item.child(index)
            for index in range(comparison_item.childCount())
        }
        elements = next(item for text, item in sections.items() if "Elements" in text)
        joints = next(item for text, item in sections.items() if "Joints" in text)

        walls = next(
            elements.child(index)
            for index in range(elements.childCount())
            if "Walls" in elements.child(index).text(0)
        )
        hinges = next(
            walls.child(index)
            for index in range(walls.childCount())
            if "Wall Shear Hinges" in walls.child(index).text(0)
        )
        assert "All Displacements" in hinges.child(0).text(0)
        assert hinges.child(0).data(0, Qt.ItemDataRole.UserRole)["type"] == (
            "comparison_all_wall_shear_hinges"
        )
        assert "W12" in hinges.child(1).text(0)
        assert hinges.child(1).data(0, Qt.ItemDataRole.UserRole)["direction"] == ("Displacement")

        reaction_types = {
            joints.child(index).data(0, Qt.ItemDataRole.UserRole)["result_type"]
            for index in range(joints.childCount())
        }
        assert reaction_types == {"JointReactions_Max", "JointReactions_Min"}

    def test_brace_axial_hinges_build_comparison_views(self, qt_app):
        from gui.tree_browser import comparison_builders
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTreeWidgetItem

        parent = QTreeWidgetItem()
        comparison_set = MockComparisonSet(
            id=1,
            name="COM-BRACE-HINGES",
            result_set_ids=[1, 2],
            result_types=["BraceAxialHinges"],
        )

        comparison_builders.add_comparison_set(
            parent,
            comparison_set,
            [MockElement(22, "D2", "Brace")],
            _everything(comparison_set),
        )

        comparison_item = parent.child(0)
        elements = next(
            comparison_item.child(index)
            for index in range(comparison_item.childCount())
            if "Elements" in comparison_item.child(index).text(0)
        )
        braces = elements.child(0)
        hinges = braces.child(0)
        assert "Axial Hinges" in hinges.text(0)
        assert "All Displacements" in hinges.child(0).text(0)
        assert hinges.child(0).data(0, Qt.ItemDataRole.UserRole)["type"] == (
            "comparison_all_brace_axial_hinges"
        )
        assert "D2" in hinges.child(1).text(0)
        assert hinges.child(1).data(0, Qt.ItemDataRole.UserRole)["direction"] == ("Displacement")

    def test_shared_result_types_keeps_types_present_in_every_set(self):
        """A type only one result set holds is not part of the comparison."""
        from gui.tree_browser import comparison_builders

        comparison_set = MockComparisonSet(
            id=1,
            name="COM1",
            result_set_ids=[1, 2],
            result_types=["Drifts", "Forces", "SoilPressures"],
        )
        available = {
            1: {"Drifts", "Forces", "SoilPressures"},
            2: {"Drifts", "Forces"},
        }

        shared = comparison_builders.shared_result_types(comparison_set, available)

        assert shared == ["Drifts", "Forces"]

    def test_shared_result_types_need_availability(self):
        """Without availability nothing is known to have data, so no type is shared (R13)."""
        from gui.tree_browser import comparison_builders

        comparison_set = MockComparisonSet(
            id=1, name="COM1", result_set_ids=[1, 2], result_types=["Drifts", "Forces"]
        )

        assert comparison_builders.shared_result_types(comparison_set, None) == []
        assert comparison_builders.shared_result_types(comparison_set, {}) == []

    def test_a_result_set_without_info_has_no_shared_types(self):
        """A member set with no availability entry has no data, so it shares nothing (R13)."""
        from gui.tree_browser import comparison_builders

        comparison_set = MockComparisonSet(
            id=1, name="COM1", result_set_ids=[1, 2], result_types=["Drifts", "Forces"]
        )
        available = {1: {"Drifts"}}  # nothing known about result set 2

        assert comparison_builders.shared_result_types(comparison_set, available) == []

    def test_section_is_skipped_when_a_result_set_lacks_the_data(self):
        """Joints section is not built when one result set has no joint data."""
        from gui.tree_browser import comparison_builders
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])

        parent = QTreeWidgetItem()
        comparison_set = MockComparisonSet(
            id=1,
            name="COM3",
            result_set_ids=[1, 2],
            result_types=["Drifts", "SoilPressures"],
        )
        available = {1: {"Drifts", "SoilPressures"}, 2: {"Drifts"}}

        comparison_builders.add_comparison_set(parent, comparison_set, [], available)

        comp_item = parent.child(0)
        sections = [comp_item.child(i).text(0) for i in range(comp_item.childCount())]
        assert not any("Joints" in text for text in sections)
        assert any("Global" in text for text in sections)

    def test_node_stores_only_the_shared_result_types(self):
        """The tree node carries the effective types, not the stored ones."""
        from gui.tree_browser import comparison_builders
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])

        parent = QTreeWidgetItem()
        comparison_set = MockComparisonSet(
            id=1,
            name="COM4",
            result_set_ids=[1, 2],
            result_types=["Drifts", "Forces"],
        )
        available = {1: {"Drifts", "Forces"}, 2: {"Drifts"}}

        comparison_builders.add_comparison_set(parent, comparison_set, [], available)

        data = parent.child(0).data(0, Qt.ItemDataRole.UserRole)
        assert data["result_types"] == ["Drifts"]


class TestClickHandlers:
    """Tests for click handler dispatching."""

    def test_click_handler_dispatches_result_type(self):
        """Test that click handler correctly dispatches result_type clicks."""
        from gui.tree_browser import click_handlers
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem
        from PyQt6.QtCore import Qt

        QApplication.instance() or QApplication([])

        # Create mock browser with signal
        browser = MagicMock()
        browser.selection_changed = MagicMock()
        browser.selection_changed.emit = MagicMock()

        # Create tree item with result_type data
        item = QTreeWidgetItem()
        item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": "result_type",
                "result_set_id": 1,
                "category": "Envelopes",
                "result_type": "Drifts",
                "direction": "X",
                "element_id": 0,
            },
        )

        click_handlers.on_item_clicked(browser, item, 0)

        # Should have emitted selection_changed signal
        browser.selection_changed.emit.assert_called_once_with(1, "Envelopes", "Drifts", "X", 0)

    def test_click_handler_dispatches_comparison_result_type(self):
        """Test that click handler correctly dispatches comparison clicks."""
        from gui.tree_browser import click_handlers
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem
        from PyQt6.QtCore import Qt

        QApplication.instance() or QApplication([])

        browser = MagicMock()
        browser.comparison_selected = MagicMock()
        browser.comparison_selected.emit = MagicMock()

        item = QTreeWidgetItem()
        item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": "comparison_result_type",
                "comparison_set_id": 1,
                "result_type": "Drifts",
                "direction": "X",
            },
        )

        click_handlers.on_item_clicked(browser, item, 0)

        browser.comparison_selected.emit.assert_called_once_with(1, "Drifts", "X")

    def test_click_handler_dispatches_all_wall_shear_hinges(self):
        from gui.tree_browser import click_handlers
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])
        browser = MagicMock()
        item = QTreeWidgetItem()
        item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": "comparison_all_wall_shear_hinges",
                "comparison_set_id": 7,
                "result_type": "WallShearHinges",
            },
        )

        click_handlers.on_item_clicked(browser, item, 0)

        browser.comparison_selected.emit.assert_called_once_with(
            7, "WallShearHinges", "AllWallShearHinges"
        )

    def test_click_handler_dispatches_all_brace_axial_hinges(self, qt_app):
        from gui.tree_browser import click_handlers
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTreeWidgetItem

        browser = MagicMock()
        item = QTreeWidgetItem()
        item.setData(
            0,
            Qt.ItemDataRole.UserRole,
            {
                "type": "comparison_all_brace_axial_hinges",
                "comparison_set_id": 8,
                "result_type": "BraceAxialHinges",
            },
        )

        click_handlers.on_item_clicked(browser, item, 0)

        browser.comparison_selected.emit.assert_called_once_with(
            8, "BraceAxialHinges", "AllBraceAxialHinges"
        )

    def test_click_handler_ignores_invalid_data(self):
        """Test that click handler handles items without valid data."""
        from gui.tree_browser import click_handlers
        from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

        QApplication.instance() or QApplication([])

        browser = MagicMock()
        item = QTreeWidgetItem()
        # No data set on item

        # Should not raise an exception
        click_handlers.on_item_clicked(browser, item, 0)


class TestBrowserIntegration:
    """Integration tests for the full ResultsTreeBrowser."""

    def test_browser_imports_correctly(self):
        """Test that browser can be imported from new package."""
        # Import from new package
        from gui.tree_browser import ResultsTreeBrowser

        assert ResultsTreeBrowser is not None
        # Backward-compat wrapper tests removed - wrapper files deleted in v2.23

    def test_browser_creates_without_error(self):
        """Test that browser widget can be instantiated."""
        from PyQt6.QtWidgets import QApplication
        from gui.tree_browser import ResultsTreeBrowser

        QApplication.instance() or QApplication([])

        browser = ResultsTreeBrowser(project_id=1)
        assert browser is not None
        assert browser.project_id == 1

    def test_browser_populate_tree_with_nltha(self):
        """Test browser populates tree with NLTHA result sets."""
        from PyQt6.QtWidgets import QApplication
        from gui.tree_browser import ResultsTreeBrowser

        QApplication.instance() or QApplication([])

        browser = ResultsTreeBrowser(project_id=1)
        result_sets = [MockResultSet(1, "DES", "NLTHA")]
        stories = []
        elements = []

        browser.populate_tree(result_sets, stories, elements)

        # Tree should have items
        assert browser.tree.topLevelItemCount() > 0

    def test_browser_populate_tree_with_pushover(self):
        """Test browser populates tree with Pushover result sets."""
        from PyQt6.QtWidgets import QApplication
        from gui.tree_browser import ResultsTreeBrowser

        QApplication.instance() or QApplication([])

        browser = ResultsTreeBrowser(project_id=1)
        result_sets = [MockResultSet(1, "Push_DES", "Pushover")]
        stories = []
        elements = []
        pushover_cases = {1: [MockPushoverCase(1, "Push_X+", "X")]}

        browser.populate_tree(result_sets, stories, elements, pushover_cases=pushover_cases)

        # Tree should have items
        assert browser.tree.topLevelItemCount() > 0


def _tree_lines(browser):
    def walk(item, depth, out):
        out.append("  " * depth + item.text(0))
        for index in range(item.childCount()):
            walk(item.child(index), depth + 1, out)
        return out

    lines = []
    for index in range(browser.tree.topLevelItemCount()):
        walk(browser.tree.topLevelItem(index), 0, lines)
    return lines


def test_result_sets_without_data_show_no_sections(qt_app):
    """Owner decision (R13): the tree shows only sections with data."""
    from gui.tree_browser import ResultsTreeBrowser

    browser = ResultsTreeBrowser(project_id=1)
    browser.populate_tree(
        [MockResultSet(1, "DES", "NLTHA"), MockResultSet(2, "PUSH", "Pushover")],
        [],
        [],
        available_result_types={1: set(), 2: set()},
    )

    lines = _tree_lines(browser)
    assert "  DES" in lines and "  PUSH" in lines
    for section in ("Envelopes", "Global", "Combined Responses", "Global Results"):
        assert all(line.strip() != section for line in lines), section


def test_only_the_global_types_with_data_are_listed(qt_app):
    from gui.tree_browser import ResultsTreeBrowser

    browser = ResultsTreeBrowser(project_id=1)
    browser.populate_tree(
        [MockResultSet(2, "PUSH", "Pushover")], [], [], available_result_types={2: {"Forces"}}
    )

    lines = [line.strip() for line in _tree_lines(browser)]
    assert "Story Forces" in lines
    assert "Story Drifts" not in lines
    assert "Floor Displacements" not in lines


def test_pushover_beam_rotations_without_beams_show_a_placeholder(qt_app):
    """Cached pushover beam rotations with no beam elements: a disabled placeholder, no views."""
    from PyQt6.QtCore import Qt

    from gui.tree_browser import ResultsTreeBrowser

    browser = ResultsTreeBrowser(project_id=1)
    browser.populate_tree(
        [MockResultSet(2, "PUSH", "Pushover")],
        [],
        [],
        available_result_types={2: {"BeamRotations"}},
    )

    matches = browser.tree.findItems(
        "Rotations (R3 Plastic)", Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive
    )
    assert len(matches) == 1
    section = matches[0]
    assert section.parent().text(0) == "Beams"
    assert section.data(0, Qt.ItemDataRole.UserRole) == {
        "type": "pushover_beam_result_type_parent",
        "result_set_id": 2,
        "category": "Pushover",
        "result_type": "BeamRotations",
    }
    assert section.childCount() == 1
    placeholder = section.child(0)
    assert placeholder.text(0) == "No beams found"
    assert placeholder.flags() == Qt.ItemFlag.NoItemFlags


def test_pushover_joint_displacements_open_a_plot_and_a_table_per_component(qt_app):
    """Each component's Plot and Table emit a selection that has a view route."""
    from PyQt6.QtCore import Qt

    from gui.project_detail.view_loaders import SELECTION_VIEWS
    from gui.tree_browser import ResultsTreeBrowser

    browser = ResultsTreeBrowser(project_id=1)
    browser.populate_tree(
        [MockResultSet(2, "PUSH", "Pushover")],
        [],
        [],
        available_result_types={
            2: {
                "JointDisplacements",
                "JointDisplacements_Ux",
                "JointDisplacements_Uy",
                "JointDisplacements_Uz",
            }
        },
    )
    [section] = browser.tree.findItems(
        "Joint Displacements", Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive
    )
    emitted = []
    browser.selection_changed.connect(lambda *args: emitted.append(args))

    children = {}
    for index in range(section.childCount()):
        component = section.child(index)
        children[component.text(0)] = [
            component.child(i).text(0) for i in range(component.childCount())
        ]
        for i in range(component.childCount()):
            browser.on_item_clicked(component.child(i), 0)

    assert children == {
        "Ux (mm)": ["Plot", "Table"],
        "Uy (mm)": ["Plot", "Table"],
        "Uz (mm)": ["Plot", "Table"],
    }
    assert emitted == [
        (2, "Pushover", f"{prefix}JointDisplacements{component}{suffix}", "", -7)
        for component in ("Ux", "Uy", "Uz")
        for prefix, suffix in (("All", ""), ("", "Table"))
    ]
    assert all(tree_type in SELECTION_VIEWS for _, _, tree_type, _, _ in emitted)
