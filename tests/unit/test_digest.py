"""Behaviour statistics read from step logs and transcripts."""

from pickplace.digest import behaviour


def step(index, action, **arguments):
    return {"index": index, "action": action, "arguments": arguments, "result": {}}


def test_sideways_move_right_after_a_grasp_is_counted():
    row = {
        "step_log": [
            step(1, "move_to", x=0.4, y=0.1, z=0.02, yaw=0, speed=0.1),
            step(2, "grasp"),
            step(3, "move_to", x=0.5, y=-0.1, z=0.12, yaw=0, speed=0.25),
        ]
    }
    events = [
        {
            "type": "response",
            "content": [
                {"type": "tool_use", "name": "grasp"},
                {"type": "tool_use", "name": "move_to"},
            ],
        },
        {"type": "response", "content": [{"type": "tool_use", "name": "finish"}]},
    ]
    stats = behaviour(row, events)
    assert stats == {
        "responses": 2,
        "batched": 1,
        "grasps": 1,
        "sideways_after_grasp": 1,
        "verified_before_finish": False,
    }


def test_lifting_straight_up_first_is_not_counted():
    row = {
        "step_log": [
            step(1, "move_to", x=0.4, y=0.1, z=0.02, yaw=0, speed=0.1),
            step(2, "grasp"),
            step(3, "move_to", x=0.4, y=0.1, z=0.15, yaw=0, speed=0.1),
            step(4, "move_to", x=0.5, y=-0.1, z=0.15, yaw=0, speed=0.25),
        ]
    }
    assert behaviour(row, [])["sideways_after_grasp"] == 0
