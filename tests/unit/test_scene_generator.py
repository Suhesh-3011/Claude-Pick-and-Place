import hashlib
import math

import pytest

from pickplace.scene import DEFAULT_CONFIG, MAX_CLUTTER, SceneSpec, generate_scene

SEEDS = range(200)
CLUTTER_LEVELS = (0, 3, 6)


def test_same_inputs_give_identical_bytes():
    for clutter in CLUTTER_LEVELS:
        assert generate_scene(7, clutter).to_json() == generate_scene(7, clutter).to_json()


def test_different_seeds_give_different_scenes():
    scenes = {generate_scene(seed, 3).to_json() for seed in SEEDS}
    assert len(scenes) == len(SEEDS)


def test_golden_scene_is_unchanged():
    # Guards against accidental changes to the generator. If you change the
    # generator or its defaults on purpose (allowed until Nov 24), update the hash.
    digest = hashlib.sha256(generate_scene(0, 6).to_json().encode()).hexdigest()
    assert digest == "1291efa4b14c6ae0dbd5a43fb253c63ebea968e26cca8135996b0ccd56357c08"


@pytest.mark.parametrize("clutter", CLUTTER_LEVELS)
def test_object_count_and_names(clutter):
    for seed in SEEDS:
        scene = generate_scene(seed, clutter)
        assert scene.clutter == clutter
        assert len(scene.objects) == clutter + 1
        assert scene.objects[0].name == scene.target
        assert len({obj.name for obj in scene.objects}) == clutter + 1


def test_target_and_zone_do_not_depend_on_clutter():
    for seed in SEEDS:
        base = generate_scene(seed, 0)
        for clutter in (3, 6):
            scene = generate_scene(seed, clutter)
            assert scene.objects[0] == base.objects[0]
            assert scene.zone == base.zone


def test_scenes_are_nested():
    for seed in SEEDS:
        three, six = generate_scene(seed, 3), generate_scene(seed, 6)
        assert six.objects[:4] == three.objects


def test_layout_constraints_hold():
    cfg = DEFAULT_CONFIG
    for seed in SEEDS:
        scene = generate_scene(seed, 6)
        target = scene.object(scene.target)
        zone = scene.zone
        assert math.hypot(target.x - zone.x, target.y - zone.y) >= cfg.min_carry
        assert cfg.region_x[0] <= zone.x <= cfg.region_x[1]
        assert cfg.region_y[0] <= zone.y <= cfg.region_y[1]
        for i, a in enumerate(scene.objects):
            assert cfg.region_x[0] <= a.x <= cfg.region_x[1]
            assert cfg.region_y[0] <= a.y <= cfg.region_y[1]
            if a.name != scene.target:
                assert math.hypot(a.x - zone.x, a.y - zone.y) >= cfg.zone_keepout
            for b in scene.objects[i + 1 :]:
                gap = math.hypot(a.x - b.x, a.y - b.y) - a.footprint_radius - b.footprint_radius
                assert gap >= cfg.clearance - 1e-9


def test_every_object_is_within_reach_and_fits_the_gripper():
    for seed in SEEDS:
        for obj in generate_scene(seed, 6).objects:
            assert math.hypot(obj.x, obj.y) < 0.80
            assert min(obj.size[0], obj.size[1]) < 0.08


def test_maximum_clutter_can_be_placed():
    for seed in range(50):
        assert len(generate_scene(seed, MAX_CLUTTER).objects) == MAX_CLUTTER + 1


def test_json_round_trip():
    scene = generate_scene(11, 6)
    restored = SceneSpec.from_json(scene.to_json())
    assert restored == scene
    assert restored.to_json() == scene.to_json()


@pytest.mark.parametrize(
    "seed, clutter",
    [(-1, 0), (1.5, 0), (True, 0), (0, -1), (0, MAX_CLUTTER + 1), (0, 2.0)],
)
def test_bad_arguments_are_rejected(seed, clutter):
    with pytest.raises(ValueError):
        generate_scene(seed, clutter)


def test_spec_rejects_inconsistent_scenes():
    data = generate_scene(0, 3).to_dict()
    with pytest.raises(ValueError):
        SceneSpec.from_dict({**data, "target": "no_such_object"})
    with pytest.raises(ValueError):
        SceneSpec.from_dict({**data, "clutter": 5})
    with pytest.raises(ValueError):
        SceneSpec.from_dict({**data, "schema_version": 99})
