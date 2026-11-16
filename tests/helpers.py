"""Test doubles shared by the unit and simulator tests."""

from pickplace.hal import Pose


class DisplaceAfterFirstDetect:
    """Perception wrapper that moves the target right after it is first seen.

    Stands in for the "object moved after detection" fault until the real fault
    injector exists. The planner is handed this instead of the backend's own
    perception; the detections it returns are true at the moment they are made.
    """

    def __init__(self, backend, scene, shift=0.08):
        self._backend = backend
        self._scene = scene
        self._shift = shift
        self.fired = False

    def detect(self):
        detections = self._backend.detect()
        if not self.fired:
            self.fired = True
            target = self._scene.object(self._scene.target)
            toward_centre = -self._shift if target.y > 0 else self._shift
            height = self._scene.table.height + target.size[2] / 2
            self._backend.displace_object(
                target.name, Pose.from_yaw((target.x, target.y + toward_centre, height), target.yaw)
            )
        return detections
