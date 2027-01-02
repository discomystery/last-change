from pipeline.metrics.units import role


def test_depth_line_matched_against_top_lines_is_shutdown():
    assert role("L3", 9, -3) == "shutdown"
    assert role("L3", 9, None) == "shutdown"
    assert role("L4", 9, 10) == "best"  # sent out against top lines but mostly in the attacking end


def test_top_line_needs_own_end_starts_to_be_shutdown():
    assert role("L1", 10, -2) == "best"
    assert role("L2", 7, -10) == "shutdown"
    assert role("P1", 8, -9) == "shutdown"
    assert role("P1", 8, None) == "best"


def test_zone_and_easy_minutes():
    assert role("L4", -2, -20) == "defensive"
    assert role("L1", 0, 15) == "offensive"
    assert role("P3", -20, 14) == "sheltered"
    assert role("L3", -12, 7) == "sheltered"
    assert role("L2", 2, 3) is None
    assert role("L2", None, None) is None
