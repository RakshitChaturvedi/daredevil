import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from engine import decide
from scenarios import inputs


def update(at, x, yaw=0, columns=(2200, 2200, 2200, 2200), history=(), uncertainty=.1, valid=True, floor=1100):
    sample, camera = inputs(yaw, at, columns, floor_mm=floor)
    sample.update(corridor=True, orientation_available=True, path_tracking=True,
                  path_pose=dict(valid=valid, at_ms=at, x_m=x, y_m=2,
                                 reference_yaw=0, uncertainty_m=uncertainty))
    return decide(sample, camera, list(history), at+10)


def confirm(at, x, **kwargs):
    _, history = update(at, x, **kwargs)
    return update(at+300, x, history=history, **kwargs)[0]


def test_detour_then_lateral_recovery_even_after_long_hold():
    before = confirm(10000, 0)
    assert before['path']['phase'] == 'following'
    detour = confirm(11000, 0, columns=(800, 850, 2200, 2200))
    assert detour['path']['phase'] == 'detour'
    assert detour['corridor']['turn_deg'] == 15
    lost, _ = update(12000, 1.2, valid=False)
    assert lost['reason'] == 'path_tracking_unknown'
    # The reference comes from the position session, so an expired or empty
    # observation history cannot silently re-anchor the original line.
    returned = confirm(25000, 1.2)
    assert returned['path']['phase'] == 'rejoining'
    assert returned['corridor']['turn_deg'] == -15
    recovered = confirm(27000, .1)
    assert recovered['path']['phase'] == 'following'
    assert recovered['corridor']['turn_deg'] == 0


def test_return_direction_blocked():
    result = confirm(10000, 1.2, columns=(700, 2200, 2200, 2200))
    assert result["path"]["phase"] == "passing_obstacle"
    assert result["corridor"]["turn_deg"] == 0
    result = confirm(11000, 1.2, yaw=20, columns=(700, 2200, 2200, 2200))
    assert result["reason"] == "return_path_blocked"
    assert "corridor" not in result


def test_left_detour_returns_right_and_heading_only_does_not_finish():
    result = confirm(10000, -1.2)
    assert result['corridor']['turn_deg'] == 15
    assert result['path']['phase'] == 'rejoining'
    result = confirm(11000, .05, yaw=345)
    assert result['path']['phase'] == 'rejoining'
    assert result['corridor']['turn_deg'] == 15


def test_uncertainty_and_floor_veto():
    for kwargs, reason in ((dict(uncertainty=.9), 'path_tracking_unknown'),
                           (dict(floor=1400), 'possible_drop')):
        result, _ = update(10000, 1.2, **kwargs)
        assert result['reason'] == reason
        assert 'corridor' not in result
