# fluxlab-engine

Pure-Python magnetostatics for circular air-core coils: B at arbitrary points, per coil and combined, with
validity masks. SI throughout, no I/O, no web dependencies; usable directly from scripts and notebooks.

See `docs/em-model.md` in the repository for the model, its assumptions and the validation gates.

```python
from fluxlab_engine import field_B, presets

scene = presets.single_coil()
print(field_B(scene.coils, [0.0, 0.0, 0.0]))  # tesla
```
