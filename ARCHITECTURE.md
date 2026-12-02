# Architecture

This is the English edition of MiniCalcium Trace. Interface text, documentation,
application errors and progress messages are translated. Dataset keys, algorithm
parameters, numerical processing, pipeline stages and the progress protocol
remain compatible with the Portuguese edition.

## Modules

- `app.py`: native viewer, interactive map, traces and video.
- `workspace_ui.py`: dataset selection and module navigation.
- `raw_import_ui.py`: configuration, subprocess monitoring and cancellation.
- `process_raw.py`: isolated MiniAn pipeline execution and export.
- `minian_defaults.py` / `minian_stages.py`: MiniAn notebook adaptation.
- `screening.py`: parameter catalog, coordinate search, score and audit report.
- `prepare.py`: Zarr v2 result conversion.
- `viewer.html`: editable browser viewer template.
- `index.html`: browser viewer with embedded example data.
- `start.sh` / `iniciar.sh`: desktop launchers.

## Data flow

Raw videos → MiniAn → A/C/S → dataset.json → viewer.

Screening repeats the pipeline for each configuration and selects a result using
the exploratory score described in the README. Computation and UI run in separate
processes; cancellation terminates the processing group.

## Local data

Processing runs locally. Experimental results, logs and raw recordings are not
part of the versioned source. The `recordings/` folder is ignored by Git. Included
demonstration artifacts derive from MiniAn's public example.

## Validation performed

The original edition was checked with Qt offscreen navigation, the 288-component
example, and a MiniAn run on a 400-frame demonstration crop that produced 92
components. The ranking metric was computed on real output. Screening budgets,
best-result selection and report persistence were checked using simulated MiniAn
subprocesses. The full 59-trial sweep has not been executed.

For the English edition, checks cover Python and JavaScript syntax, dataset and
parameter parity, unchanged Python operations apart from translated text and
numeric display punctuation, English workspace/viewer controls, multiple-cell
comparison and the parameter catalog in Qt offscreen mode. These checks assess
technical behavior rather than scientific validity of the identified cells.
