# MiniCalcium Trace — English edition

A desktop application for analyzing and visualizing neuronal calcium activity
recorded through microendoscopy. This repository is the English counterpart of
[MiniCalcium Trace](https://github.com/lorenzoccn/minicalcium-trace), with the same
processing pipeline, dataset format and example data.

## Installation

Development environment verified: Linux, Python 3.12 and PyQt5.

```sh
git clone https://github.com/lorenzoccn/minicalcium-trace-en.git
cd minicalcium-trace-en
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-app.txt
python app.py
```

Install FFmpeg and FFprobe using your system package manager. Install
`requirements.txt` as well to convert existing MiniAn results. To process raw
videos, configure a separate environment following the
[official MiniAn instructions](https://github.com/miniscope/minian) and select
that environment's Python executable in the analysis module. MiniAn is not
installed by the viewer's requirement files. The integration has been tested in
the development environment, rather than across all MiniAn and Dask versions.

You may also launch with `bash start.sh`. The original `iniciar.sh` launcher is
retained for compatibility. To open a processed dataset directly:

```sh
python app.py /path/to/dataset.json
```

## Workspace and modules

1. Choose **Use example data**, **Select videos…**, or **Open processed dataset…**.
2. Open **MiniAn analysis** to process raw videos and compare parameter settings.
3. Open **Neuronal correlations** to explore a processed dataset.
4. Use **← Modules** to return to the workspace while preserving your selection.

Raw videos must be analyzed before correlations can be viewed. The example
includes a processed dataset and matching video. To reprocess it, obtain the
original `pipeline-demo` videos from MiniAn and select their folder. The app does
not require the original developer's filesystem paths.

## Included example

- Source: the public `pipeline-demo` dataset from MiniAn.
- Processed output: 288 cellular components, 2,000 frames, 752 × 480 pixels.
- Video: `msCam1.avi` through `msCam10.avi`, concatenated in numerical order and
  converted to MP4 for playback.
- Nominal rate: 20 frames/s; independent acquisition timestamps are unavailable
  for checking dropped frames.
- The included dataset uses MiniAn's supplied demonstration results. It is not
  the output of a new full reprocessing run.

## Viewer controls

- Play or seek through the recording using the timeline.
- Drag the map to rotate and tilt the view; **Reset camera** restores it.
- Click a cell or choose its identifier to set the target.
- Use Shift + click, the comparison selector, or the association table to add or
  remove multiple comparison cells. Use **Clear** in the desktop viewer to reset
  comparisons.
- Switch between C (estimated calcium activity) and S (deconvolved events).
- Enable associations to display up to ten positive correlations above the
  threshold for the target cell.
- Click a trace to seek to that point in the recording. Resize the desktop panes
  with the divider.

Video decoding runs in the background. Video resolution is reduced for display
and cached frames are limited to approximately 180 MB; traces retain their full
resolution. Without FFmpeg, traces remain available. Datasets without a frame
rate display frame indices; animation uses 20 frames/s for inspection without
assigning seconds to the acquisition.

## Browser version

Open `index.html` in a browser and keep `demo.mp4` in the same folder. No server or
package installation is required for the example. The data is processed locally
and is not sent to an external service. Raw-video processing is available in the
Python desktop application. The browser viewer can import the resulting
`dataset.json`.

## Scientific interpretation

Coordinates are in pixels, with the origin at the upper-left corner and y
increasing downward. Centers are intensity-weighted averages of footprint pixels
at or above 20% of the footprint maximum. The same threshold defines displayed
footprints, with graphical subsampling. Component `unit_id` values are preserved
and checked between A, C and S.

The plane has unknown z coordinates. There is no volumetric reconstruction or
atlas alignment. Rotating the view changes the camera, not neuronal depth.
C and S are normalized by each cell's maximum for display; brightness does not
measure depth. Raw video may move relative to the corrected spatial maps.

Edges are Pearson correlations of C across the entire recording, without
direction. The table continues to use C when S is displayed. This version does
not perform residual-motion correction, behavioral confound adjustment,
significance testing, multiple-comparison correction, synapse inference, engram
identification or sequence detection. Changing the correlation threshold is not
a statistical test.

## Import existing MiniAn results

The first adapter accepts Zarr v2 arrays without additional filters, with A
chunked as one complete cell footprint per chunk. It fails explicitly for
mismatched identifiers or missing chunks. Universal format/version support is
not implemented.

In an environment containing the packages in `requirements.txt`:

```sh
python prepare.py /path/to/minian/results --output /path/to/export --fps 20
```

Omit `--fps` to use frame indices as the time unit. The converter creates
`dataset.json`, `index.html` and `validation.json`. It does not copy or link a
video automatically. Importing another dataset in the browser disables the
previous example video to avoid implying a match.

`viewer.html` is the editable web template. `index.html` embeds the example data.
The native viewer also accepts a `video` field naming a video in the same folder
as its dataset. Unlinked datasets do not inherit the example video.

## Raw-video analysis

**MiniAn analysis**, or **Import videos** inside the viewer, provides an input
folder, a new/empty output folder, the Python executable with MiniAn, a filename
regular expression, worker settings and editable JSON parameters. Videos are
sorted naturally (1, 2, …, 10). This first integration requires matching
resolution and nominal frame rate across files.

The pipeline performs preprocessing, motion correction, initialization, spatial
and temporal refinement, then exports a dataset, matching video and local web
page. **Open result** loads the result into the viewer. The source records the
actual input folder. `import.json` records files and settings; `processing.log`
contains the execution log. Cancel terminates the process group and keeps partial
files for diagnosis. Use another empty folder to restart.

Parameters override the groups in `minian_defaults.py`, for example:

```json
{"param_denoise":{"ksize":5},"param_seeds_init":{"wnd_size":1000}}
```

Initial values come from the MiniAn notebook. They are not a universal calibration;
review the identified components and traces before scientific use.

## Parameter screening

Screening uses a bounded coordinate search. The baseline counts as one trial,
and each alternative runs the entire pipeline. The default budget is 59 trials;
reduce it for a shorter screening run. **Include all catalog alternatives** sets
the budget to cover the proposed alternatives (59 trials with initial settings).
This can take hours and consume substantial disk space.

The adapter exposes 42 parameter fields in JSON. Structural methods, the temporal
dimension and chunk sizes stay fixed in the automatic search and can be edited
manually. This does not expose every argument in every MiniAn release. The table
distinguishes pending, tested, partially tested, budget-limited and fixed fields.

Every candidate uses the same raw reference: up to 48 evenly spaced frames and
4,096 pixels selected with a fixed random seed. Amplitudes for spatial footprints
are fitted on half the pixels; normalized reconstruction error is measured on
the other half. The score adds `0.01 × component count / fitting pixel count`.
The fit includes a spatially uniform background term and ridge regularization
of 0.01. Lower scores are preferred.

This is an exploratory reconstruction heuristic that is sensitive to motion and
background. It does not validate cells, synapses or engrams, independently assess
deconvolution quality, guarantee a global optimum or assess stability across
runs. The search is sequential and does not test all parameter combinations.
Frequency values retain MiniAn's native units.

Each trial preserves its full results and log. `screening.json` records source
paths, file sizes and modification times, configurations, metrics, failures,
decisions and parameter coverage. `selected_dataset` identifies the recommended
result. **Open result** opens it for review. Cancellation preserves completed
artifacts; searches cannot automatically resume and need a new/empty output
folder.

## Architecture, validation and attribution

See [ARCHITECTURE.md](ARCHITECTURE.md) for module responsibilities and validation
performed, and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for attribution.
`minian_defaults.py` and `minian_stages.py` derive from MiniAn's notebook under
GPL-3.0-or-later; the original license is included as `LICENSE-MiniAn`.
The adapter does not modify the selected MiniAn environment.
