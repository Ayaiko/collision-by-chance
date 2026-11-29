# Small and oblique color-shape markers

This frozen set contains 21 public photographs selected and manually labeled without running or inspecting either detector. Four show printed or cut-paper shapes; 17 show outdoor scenes including hiking blazes and ski signs. The set contains 23 target objects across 17 positive photos. Three photos show only distractors, and one shows an unmarked ski slope. Several markers share a photograph, photographer or setting.

| Target | Objects |
| --- | ---: |
| Green circle | 3 |
| Red triangle | 10 |
| Blue square | 10 |

| Apparent size and view | Objects |
| --- | ---: |
| Small, tilted | 8 |
| Small, frontal or unclear | 9 |
| Larger, tilted | 1 |
| Larger, frontal or unclear | 5 |

## Annotation rules

The resize rule was fixed before annotation. Each full photo was oriented according to its source metadata and resized to fit 480 × 480 pixels, preserving aspect ratio, without enlargement. The inputs are JPEGs without annotation graphics. Boxes enclose the visible colored ink or paper. The origin is the upper left and the right and bottom edges are exclusive. Source-scale inspection assisted placement of the smallest boxes.

For each target, `small` is true when the longer box side is at most 32 pixels in the saved input. `tilted` is a manual assessment of a visibly oblique viewing plane. Evidence includes a foreshortened disk, a square projected as a narrow parallelogram, or a visibly receding carrier sign or painted backing. A rotated shape on a front-facing sheet has `tilted: false`. Views with insufficient visual evidence also receive false. Each true value has a short explanation in `tilt_evidence`. No physical camera angle was measured.

Targets are the actual filled color-and-shape symbols, including symbols integrated into signs. The white backing of a painted blaze is outside its box. Surrounding text, foliage, posts and ordinary scene content are background. Selected other-colored shapes and blazes are tagged `unknown` as explicit distractors. The low-resolution marks can be only a few pixels across; a one-pixel annotation difference can therefore change an IoU-based match. Three strongly foreshortened blue squares share one ski sign photograph.

## Selection and attribution

The outdoor positives were selected from Wikimedia Commons descriptions and hiking or ski signage categories. The indoor examples came from public Roboflow project samples. Images were screened visually for identifiable marks, different layouts, and applicable licenses. Four indoor photos and their arrangements, and all 17 outdoor photos, differ from the two prior photographic manifests at commit cafffc74. The minimum 64-bit grayscale difference-hash distance was 15 against online, 17 against holdout, and 20 within this set. This convenience sample emphasizes hard views and small symbols. It does not estimate the prevalence of these appearances in a rover course.

The `provenance.json` entry for each saved file gives its author, credit, image and source-page URLs, applicable photo license, changes, and SHA-256 hashes for the downloaded file and redistributed JPEG. The saved photo inherits its listed source license, including share-alike where applicable. Wikimedia inputs use the published thumbnail URLs, and Roboflow inputs use original JPEG URLs.

The SHA-256 of the frozen `manifest.json` is `e30f98133fafd910a8eeab3418055190d1910b783da8345f5a76cd90ee4e3a43`.
