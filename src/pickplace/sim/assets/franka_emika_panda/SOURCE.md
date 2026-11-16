# Source of this folder

Franka Emika Panda model from MuJoCo Menagerie, copied unmodified.

- Repository: https://github.com/google-deepmind/mujoco_menagerie
- Folder: `franka_emika_panda`
- Commit: 370c43965323c0944b433b202aac5058b5f907a9
- Copied: Nov 16, 2026
- License: Apache 2.0, see `LICENSE` in this folder

Copied: `panda.xml`, `assets/`, `LICENSE`, `README.md`, `CHANGELOG.md`.
Left out because this project does not use them: the MJX variants (`mjx_*.xml`),
`panda_nohand.xml`, `hand.xml`, `scene.xml` and the preview image `panda.png`.

Nothing in this folder is edited. The table, objects, lights and cameras are
added in code by `pickplace/sim/model.py`.
