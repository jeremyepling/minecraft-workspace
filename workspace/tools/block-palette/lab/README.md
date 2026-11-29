# Clear-noon Minecraft palette experiment

The Java 26.3 save contains a pump house, repair hall and signal house on a smooth-stone superflat world. A datapack builds and verifies the structures. The manifest stores coordinates, states and side textures. The live client records a framebuffer PNG, camera pose, dimensions, vertical field of view and weather for each view. The world checker independently reads the saved blocks and the clock.

## Reproduce the comparison

Run from the workspace root with NumPy and Pillow installed. The supplied captures and layout suffice for the benchmark. The transfer check also reads the labelled workshop F2 fixture under `builds/block-palette`.

```powershell
$lab = 'builds/palette-lab'
$atlas = 'builds/block-palette/26.3/atlas.json'
$tool = 'tools/block-palette/lab/benchmark.py'
$env:OPENBLAS_NUM_THREADS = '1'
python $tool calibrate --root $lab --atlas $atlas
python $tool test --root $lab --atlas $atlas
python $tool transfer --root $lab --atlas $atlas
python $tool refine --root $lab --atlas $atlas
python $tool rear --root $lab --atlas $atlas
```

Use a fresh output directory to build another copy with `make_fixture.py --out <directory>`. The capture driver is in `../lab-capture`. It uses the cached client, assets, and JDK on this PC. Run the capture through the workspace isolated scripted-client launcher. `launch_capture.py --lab <directory>` captures four views, and `--rear-only` captures the fifth from a separate copy of the finished save. After client exit, `verify_world.py --layout <layout.json> --world <save> --out <report.json>` checks the on-disk states.

## What the numbers measure

The forward and left views supply labelled examples. The right view selects a method. The elevated view tests the initial selection. A stable hash of XYZ keeps physical blocks used in training out of both comparison sets. Class-balanced top-choice accuracy is the primary selection metric. Color exclusions, score and lead thresholds remain active in all runs.

Camera projection and occupancy establish visible wall faces and the independent expected corners. Each scored plane must span at least three blocks on each axis and have at least twelve usable faces. Crops must fit in the image with an edge of at least eight pixels and have unobstructed sightlines across a 5 × 5 face sample. The T1 evaluation supplies the plane outline and viewing direction, perturbs the initial grid origin and pitch, and fits the lattice from image seams. Known corners are scored separately to isolate material errors. These checks cover vertical wall faces.

The first round compared atlas-only scoring, brightness learned from the lab, similarity to actual rendered patches, and a combination. A second round tested a conservative rule after the combined model confused light and white concrete on the older workshop F2. The conservative rule can boost a weak atlas candidate when a rendered patch supports it. It cannot lower the underlying atlas score or replace an accepted prediction. The final rule was selected before scoring the fresh north-side view. The older workshop F2 was a development check for this second round.

`selection.json`, `holdout.json`, `transfer.json`, `refinement.json`, and `rear-test.json` preserve both rounds. `rear-predictions.json` gives all final predictions by physical block. For inference pass `tested-profile.npz` via `-RenderProfile` to the normal stage-2 wrapper. The source atlas digest is verified. Real-frame training here covers daylight vanilla rendering; shader transfer remains an empirical question.

## Full vanilla block registry fixture

From the workspace root, run `python tools/block-palette/lab/make_core_fixture.py --out builds/core-lab-26.3` with a fresh fixture directory. The generator bootstraps the installed vanilla 26.3 client classpath and exports default block states directly from its block registry to `registry.json`. It generates a smooth-stone superflat save under `fixture/saves/Palette Lab`. Each panel is built by the named datapack function `palette_lab:page_<number>` after its chunks load. The generated `views.json` provides target coordinates, camera position and split.

Each ID appears once per split on different physical panels. Fixed, split-specific shuffle seeds vary the surrounding blocks, while camera angle and distance differ between splits. Placements use the default state and strict placement. The sampler manifest covers block IDs including multipart, transparent, invisible and transient blocks. The nullable south face texture label is available only when the model for the default state resolves to one untinted, full cube face and all model alternatives agree. Several block IDs can share a texture. A recorded placement mismatch or invisible block should be excluded from visual ID accuracy. This fixture enumerates registry entries; nondefault property combinations require separate fixtures.

### Compare real-frame methods

From the workspace directory, run the following after the catalog client capture and audit. The first command fits separate libraries for whole-block appearances and south-face textures. The second applies the texture library to a geometry export.

```powershell
$lab = 'builds/core-lab-stable-26.3'
$env:OPENBLAS_NUM_THREADS = '1'
python tools/block-palette/lab/rendered_retrieval.py $lab --atlas builds/block-palette/26.3/atlas.json
$lib = "$lab/face_textures/softened-library.npz"
python tools/block-palette/lab/rendered_retrieval.py $lib --geometry builds/palette-lab/reference-review/geometry.json --out "$lab/reference-ranking.json"
```

The standard Run-Palette.ps1 entry point accepts the same library via `-RenderedLibrary` and writes a second ranking beside the atlas result. Its distances rank the nearest blocks. The gap is relative to the second choice. The clear-noon validation applies to that scene and cannot establish confidence in a shader photograph.

The catalog benchmark uses known projected cell corners to isolate material recognition. A whole-block crop of a narrow or recessed model can include the gray mounting board. Exact block ID scoring counts visually identical IDs separately. Face-texture scoring combines IDs that share the same south texture. The matcher compares color, aligned pixel patterns, brightness differences at three separations, and a coarser pattern. The softened library additionally uses 6-, 10- and 13-pixel versions of the training faces. Validation chooses its method by mean clean and degraded class-balanced accuracy. Reports include one independent physical placement per ID and a held-out camera angle. The warm and cool blur checks are deterministic synthetic transformations of real frames.
