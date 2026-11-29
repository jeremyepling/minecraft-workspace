# Reference images to Minecraft block palettes

The general image-to-build workflow and version calibration now live in [Minecraft Image Reconstruction](https://github.com/jeremyepling/minecraft-image-reconstruction). This directory retains the original workshop experiment and its review history.

### Block-face pipeline and review feedback

The normal runner uses two stages. For the workshop reference it selects the T1 plane layout by image hash. For another image, use `-Layout` or place an `<image stem>.planes.json` beside it. Use `-GeometryOnly` for boundary review. For a material-only revision, pass `-Geometry` with the reviewed geometry file to reuse the fixed crops.

```powershell
.\Run-Palette.ps1 -Image $reference -Output $run
.\Run-Palette.ps1 -Image $reference -Geometry "$run/geometry.json" -Output $run
```

Route each review comment by what it corrects:

- **Geometry (stage 1).** Wall planes, perspective, pitch, origin, seams, visibility and samples crossing faces. Record outline approvals with the image hash, geometry revision, cell ID and quadrilateral. After a geometry edit, compare affected corners with prior approvals and rescore changed crops.
- **Material (stage 2).** Block names, atlas candidates, lighting, texture shape and ranking on an aligned face. Reuse the saved geometry. Keep a user's material identifications separate from automatic results.
- **Both.** If a comment identifies a material and a sample that spans two faces, correct the geometry first and then evaluate the material on the corrected crop.

F1 through F9 have approved T1 outlines in the front-grid run's `alignment-feedback.json`. `grid_material_review.py` joins predictions and approvals by plane and cell and verifies the recorded corners for the displayed revision.

Stage 2 also checks whole-face color on the white-balanced crop before publishing its texture shortlist. It averages the interior in linear RGB, normalizes mean brightness, and measures distance along the two CIELAB chromatic axes. A distance above 18 excludes a candidate on well-supported white balance. The limit widens to 27 on weak white balance. Deep-shadow and heavily clipped crops skip this veto. The threshold is the rounded-up 99.5th percentile of true-color distances from seeded distorted atlas controls. Use `check_face_color.py --data <block-palette builds> --out <report.json>` to repeat the calibration and independent checks. The full run records the first two pre-filter guesses and their distances, including any exclusions. Shape and microtexture still determine the order among survivors.

The [clear-noon palette experiment](lab/README.md) adds an optional stage-2 profile learned from actual Minecraft frames. Supply `-RenderProfile <tested-profile.npz>` together with the existing geometry. The tested profile preserves accepted color-eligible atlas predictions and uses rendered examples to help unresolved faces. The plain atlas matcher remains the default for unknown lighting.

### Legacy coarse surveys and comparisons

From this folder, run the following in PowerShell. The wrapper uses the bundled Python on this PC. An alternative Python 3.11+ environment needs Pillow and NumPy.

```powershell
.\Run-Palette.ps1 -Image C:\images\building.jpg -Version 26.3 -Roi 325,90,752,810
```

Use `-Config workshop-regions.json` for the supplied workshop reference. For another image, use a rectangular ROI or provide its own JSON with named sample rectangles, optional neutral anchors, and optional texture families. Coordinates are source pixels, with exclusive right/bottom edges. The default covers a 5 × 4 grid. Crop or bound the building to avoid analyzing sky and interface elements. Supply `-Jar`, `-Cache`, `-Output`, or `-Python` to override the defaults.

* **Atlas.** `atlas.py` reads all vanilla Java block PNGs from the local client jar. `atlas.json` records the source path, art rectangle, model-face IDs, particle-only associations, tint and animation information. Animated textures use their declared first frame. The atlas and numeric texture descriptors are cached by content.
* **Normalization.** The matcher estimates a diagonal linear-RGB white balance from neutral anchors or bright low-chroma patches, rejects outliers, limits correction, and preserves neutral luminance. With insufficient support it uses identity. The PNG estimates the color cast. Exposure, local shadows, fog and custom texture packs remain sources of uncertainty.
* **Ranking.** The matcher compares overlapping patches with atlas descriptors for color, fine and coarse contrast, and horizontal and vertical edges. It allows bounded brightness changes, mip blur and alpha backings. Biome-tinted-only faces and sprites without a mapped model face are excluded from color proposals. Output includes the top unrestricted sprite names as a cross-check against any chosen material family. A confidence label describes fit, vote agreement and separation from the runner-up. It is a heuristic, not a probability. Flat atlas art cannot identify a shape or recover every model UV and rotation.
* **One build and one screenshot.** For a known layout, record comparable `build_box` rectangles in the config. Use `check.py` with the previous screenshot to skip regions already within tolerance. `plan.py` uses approved physical placements and existing cells in the layout file, holds ambiguous regions, and emits a single guarded Minecraft function. The distributed workshop example includes its exact layout and plan. A new building needs its own geometry and world coordinates. After applying, take one same-camera F2 screenshot, run the check once and report the result, including any misses.

Use `shortlist.json` for the small per-image result. The full `matches.json` includes scores, runner-up separation, mapped block IDs and individual patch votes. `normalized.png` and `samples.png` show the correction and sampled areas. No network or model calls are involved.

### Match the pattern on individual block faces

Add a `detail` section to the image config to enable the face matcher in the same wrapper. The workshop config gives a working example. Trace each flat wall with four corners in top-left, top-right, bottom-right, bottom-left order. Estimate its width and height in blocks from seams or window spacing. Set `group` to the candidate family and use `include` for additional texture patterns. `report_textures` selects the rows to illustrate after all candidates have competed.

`detail.py` slides a square in the wall plane, tests three nearby scales, and rectifies each sample to 16 × 16. The central 12 × 12 pixels supply a luminance pattern, 96 reproducible pairs of nearby pixels drawn across 16 spatial zones, and the positions of green flecks. The luminance comparison removes a smooth lighting gradient. The green channel measures variation within the face, so a uniform cast cannot supply moss evidence. Each opaque atlas candidate gets four orientations and two blur levels. A weak color penalty helps break ties.

`face-matches.png` marks the strongest surviving patch for each requested texture and shows the actual reference pixels beside the aligned atlas candidates. `face-matches.json` lists the wider search, rejected proposals and score leads. A proposed face passes at a score of 0.63 and a lead of 0.08 above the next texture. Overlapping alignments are suppressed. The scores are heuristic similarities. An estimated grid, shadow, or missing resource pack can make a material unresolved.

The package includes a labelled F2 screenshot check. Run it from this tools folder:

```powershell
$data = '../../builds/block-palette'
python validate_detail.py --atlas "$data/26.3/atlas.json" --config workshop-regions.json --screenshot "$data/workshop/in-game.png" --fixture "$data/texture-test/saved-faces.json" --out "$data/texture-test/validation.json"
```

The check compares the original spatial matcher with exposure-adjusted mean color on the same 933 projected faces. It also shuffles pixels within each face while preserving its histogram, then repeats the spatial check. A separate lower-pier test uses approximate block dimensions and sliding windows to measure sensitivity to unknown boundaries. Labels come from the saved world. The uploaded reference has no machine-readable block labels.

### Reproduce the larger stone survey

The default for new detail scans is now mild luminance sharpening on rectified samples and a search stride of one tenth of a projected block. An explicit detail method of `{}` reproduces the previous one-fifth stride and raw samples. Each matcher tests the same atlas and three block sizes. The survey outlines and estimated local block sizes are in `workshop-survey.json` and its base file.

From this tools folder, use the following commands with Python, Pillow and NumPy. In PowerShell, setting `$env:OPENBLAS_NUM_THREADS='1'` can reduce threading overhead for the small matrices.

```powershell
$d = '../../builds/block-palette'
$o = "$d/stone-survey"
python rank_methods.py --atlas "$d/26.3/atlas.json" --config workshop-survey.json --fixture "$d/texture-test/saved-faces.json" --screenshot "$d/workshop/in-game.png" --out $o
python detail.py "$o/reference.jpg" --config "$o/selected-config.json" --atlas "$d/26.3/atlas.json" --out $o
python survey_sheet.py --image "$o/reference.jpg" --atlas "$d/26.3/atlas.json" --out $o
python check_atlas_controls.py --atlas "$d/26.3/atlas.json" --out $o
```

The primary ranking uses the requested textures on a 112-block wall with approximate spacing. A correct accepted call adds one true positive, an incorrect call for a target adds a false positive, and a missed target adds a false negative. Micro F1 equals twice the true positives divided by the sum of target predictions and actual target faces. Ties use first-place accuracy on 933 faces with known boundaries. The pier belongs to that same F2 image. Inspect `per-stone-benchmark.csv` for the actual denominators. The optional synthetic control adds known slab-side and cobbled-deepslate positives using blur, resampling, lighting variation and JPEG compression. The map numbers locate passing examples. A texture with zero passing patches is marked unresolved. Counts refer to distinct detector patches within the specified surfaces.

### Review rounded versus smooth stone

After scanning each wall, the matcher compares the shortlisted faces with a shape descriptor. It measures relative contrast and looks for bright or dark islands surrounded on four axes at radii of one, two and three texture pixels. Pooling those measurements across the patch makes them insensitive to the precise position of an individual fleck. Each candidate uses 48 seeded atlas renderings with varied phase, blur, lighting and compression. Strong positional calls keep their original scores. Weaker calls receive a penalty based on their distance from the three closest shape examples of each material.

Each result records the positional call and six nearest texture shapes. A below-threshold call remains unresolved on the map. A reviewed example uses a source-image hash and a separate user label. It contributes no training samples or automated passes. Set `review_shapes` to `false` inside the detail config to reproduce a scan without the shape check.

```powershell
python check_marker.py --data "$d" --out "$d/marker-3"
```

This audits the original marker 3 at its recorded coordinates, checks the saved-world faces, and rebuilds the map from the cached face proposals. The test includes exact face boundaries, displaced crops, and the approximate-grid garage pier. Extra registration offsets are experimental and are reported separately.

### Reproduce the workshop build decision

Use the bundled Python (or pass its absolute path in place of `python`). Set `$run` to the workshop result folder and `$previous` to the pre-pass game screenshot.

```powershell
python check.py --normalized "$run/normalized.png" --screen $previous --config workshop-regions.json --out "$run/baseline.json"
python plan.py --matches "$run/matches.json" --baseline "$run/baseline.json" --layout "$run/layout.json" --out $run
```

Install the emitted `one-pass.zip` into that world's `datapacks` directory, reload the pack, and run `/function palette_pass:apply`. The function checks the source block at each position before replacing it. Use the installed world's data pack format in the layout. After capturing the result, run:

```powershell
python check.py --normalized "$run/normalized.png" --screen $newScreenshot --before $previous --config workshop-regions.json --out "$run/verification.json"
```

The screenshot check compares mean CIE76 color distance and a fine-contrast difference on corresponding, resampled crops. The fixed screening thresholds are 9 and 0.04, respectively. The report gives each region’s actual values so the user can judge a threshold miss visually.
### Geometry-first façade review

For the supplied reference, the PowerShell runner detects the image fingerprint and uses `front-planes.json`. For another perspective image, pass its own `-Layout` with approximate plane outlines, apertures, long architectural edges and a starting block size for the first plane. Parallel vertical façade planes share the same camera directions. Trace other orientations as separate layout groups in separate runs.

```powershell
.\Run-Palette.ps1 -Image $reference -GeometryOnly -Output $run
python grid_review.py --image $reference --samples $previousSamples --layout front-planes.json --out $run
python match_grid.py --image $reference --geometry "$run/geometry.json" --atlas $atlas --config $config --out "$run/grid-matches.json"
```

`geometry.py` snaps long-edge endpoints within a three-pixel corridor, estimates two vanishing directions, and rectifies each plane. It fits the period and phase of repeating color and brightness transitions. Neighboring parallel planes share a square-block metric while retaining their own depth scale and grid origin. The JSON records the corners of each proposed cell, its plane, integer grid coordinates, and mask coverage. Occluded outlines are manually seeded. Faces with at least 90% mask coverage are saved as fixed 16 × 16 crops in `faces.png`. A cell inferred across a uniform wall is a grid prediction. Internal slab seams can occur within one cell.

`match_grid.py` checks the source and crop hashes, reads those exact crops and returns candidate textures keyed by plane and grid coordinates. Pass the image's color anchors and material groups in its match config. The second stage cannot reposition a cell. The legacy coarse search remains available on other images without a plane layout.

### Dimension and location pipeline

`Run-Palette.ps1 -Image $reference -Geometry $grid -DimensionsOnly -Output $run` reads the fitted lattice and writes `dimensions.json`. Each plane has a width, height, image outline and block-center locations. The front elevation coordinates use the configured pixel origin and reference plane, with right and up positive. Points on recessed or projecting walls have parallax in that flattened view. Configure adjacent width and height spans in the layout's `dimensions` section. Each span uses its own inverse perspective transform and the total is rounded after summing. An optional measured side-wall span supplies depth. A missing depth span produces a null depth. Roof fittings have a separate allowance.

`-MaterialsOnly` reads the same grid and scores the rectified crops. `-GeometryOnly` exports the shared lattice and crop sheet. The normal combined run writes both dimensions and material results when scene landmarks are available. For a saved rebuild, `lab/check_workshop_rebuild.py` independently scans the world to report occupied XYZ bounds, size and placement discrepancies.

Workshop material selection uses a façade palette and the atlas and rendered rankings. Reviewer suggestions can supply test cases for future matcher experiments. The selection function receives only the palette and ranking evidence. Cell coordinates join its decision to the world after scoring. Each cell's choice or abstention is recorded in `material-assignments.json`. An abstention preserves the existing shell finish.
