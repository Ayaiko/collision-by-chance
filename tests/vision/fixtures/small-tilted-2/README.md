# Second blind validation set for small and oblique markers

These 17 new source photographs were selected and manually annotated independently of the detectors. Twelve photos contain targets, four contain annotated distractors only, and one is an unmarked scene. Selection combined two indoor robotics display boards, bench-top tokens, printed or painted navigation markers, a photographed aerial field of colored shapes, a blue Montessori square, a tangram with its on-screen companion, printed garment and floor-mat dots, and real backgrounds. Source identifiers are unique across all four photographic sets.

| Target | Objects |
| --- | ---: |
| Green circle | 11 |
| Red triangle | 5 |
| Blue square | 5 |

| Apparent size and view | Objects |
| --- | ---: |
| Small and tilted | 7 |
| Small with no clear tilt | 4 |
| Larger and tilted | 6 |
| Larger with no clear tilt | 4 |

The same full-frame processing and annotations apply as in [the first set](../small-tilted/README.md). Each source raster is oriented from EXIF, converted to RGB, proportionally fitted inside 480 × 480 without enlargement, and saved as a JPEG. Coordinates refer to the saved raster in pixels, with exclusive right and bottom edges. Each target has a `small` flag for a longest box side of 32 pixels or less. A true `tilted` flag indicates visible foreshortening or skew of the marker or its support plane. Each such label has written visual evidence. Rotation within the image plane alone is insufficient.

Six photos contribute the 11 small objects and seven photos contribute the 13 tilted objects. Three photos contribute the seven small-and-tilted objects. Five of those appear on a single printed garment and follow its curved side. Several other dots on one game mat also share a viewing plane. Aerial objects were inspected at the source's 6000 × 3376 resolution. In the 480-pixel evaluation photo the blue field square occupies approximately four pixels along its longest visible side, so a one-pixel placement error matters for overlap scoring. One ski-square sign is partially concealed by a branch. Numbered dayboards, painted blazes, printed shapes on curved fabric, and paper shapes on a screen extend the scene types beyond a flat sign in a rover maze. Small unidentified equipment fragments near frame boundaries and ordinary scene contents are background. Explicit unknown annotations cover selected distractor symbols. The sample does not measure their population prevalence.

The minimum 64-bit grayscale difference-hash distances were 13 against online, 15 against holdout, 16 against small-tilted, and 20 within this set. Candidate images were also visually reviewed to avoid including similar layouts from a shared scene. The source photographs remain subject to their individual licenses. Author credit, original page, exact downloaded asset, source and redistributed file hashes, transformations and license are recorded in [provenance.json](provenance.json). Where a photo is offered under share-alike, its redistributed copy carries the same license. The NOAA photograph's file page documents its public-domain status.

Frozen manifest SHA-256 is `5bb5b078074519cfde472b8f2197b11250638d770de56125ade1faed3b92929e`.

## Source-resolution replay

The `source-detail` directory contains the same 17 photographs prepared a second time from the exact downloaded files recorded in [provenance.json](provenance.json). Applied EXIF orientation and RGB conversion, resized with Pillow LANCZOS to fit within 1280 × 1280 without enlargement, and encoded JPEG at quality 95. The source credit and license in each corresponding provenance entry apply to this derivative as well. [Hashes of the actual replay inputs](source-detail/SHA256SUMS).

Ground-truth coordinates are projected from the 480-pixel manifest by each axis's actual size ratio, retaining fractional edge coordinates. Small/tilted flags refer to the original annotations, so both resolutions evaluate the same objects and subgroup membership.
