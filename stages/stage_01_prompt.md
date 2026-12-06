# Stage 1 — Video Loading and Dataset Inspection

## Instructions for the VS Code AI coding agent

Act as a computer vision and biomedical signal processing engineer.

We are developing an unsupervised remote photoplethysmography (rPPG) extraction system using temporal superpixels, without face detection, facial landmarks, predefined facial regions of interest (ROIs), or deep learning.

We will implement the project incrementally, one stage at a time. **Implement ONLY Stage 1 and stop after testing it.**

## 1. Input data

My workspace contains two UBFC-rPPG dataset files:

- `vid.avi` — original RGB video.
- `ground_truth.txt` — reference physiological measurements.

Inspect the existing workspace and locate these files before proceeding. The preferred layout is `dataset/subject1/`, but support configurable paths if the files are already located elsewhere. Do not move, overwrite, or modify the original data without permission.

## 2. Project setup

- Use the existing Python virtual environment if available; otherwise create `.venv`.
- Install the necessary dependencies: `opencv-contrib-python`, `numpy`, and `matplotlib`.
- Avoid installing both `opencv-python` and `opencv-contrib-python` in the same environment.
- Create or extend the following project structure without overwriting unrelated existing work:

```text
Temporal_Superpixel_rPPG/
├── dataset/
│   └── subject1/
│       ├── vid.avi
│       └── ground_truth.txt
├── src/
│   ├── __init__.py
│   ├── video_loader.py
│   └── ground_truth_loader.py
├── outputs/
│   └── stage1/
├── main.py
├── requirements.txt
├── .gitignore
└── README.md
```

## 3. Video loading and inspection

Implement modular video loading using OpenCV.

- Verify that the video opens and contains readable frames.
- Extract and print video width, height, FPS, total frame count, estimated duration, frame data type, and number of colour channels.
- Distinguish metadata-reported frame counts from actual decoded counts where necessary.
- Extract five representative frames distributed throughout the video and save them in `outputs/stage1/`.
- Convert BGR to RGB correctly when displaying with Matplotlib. Use the appropriate channel order when saving with OpenCV.
- Preserve the original resolution, FPS and timing information. If per-frame timestamps are unavailable, derive nominal timestamps from frame index and FPS and document this limitation.
- Release video resources properly.

## 4. Ground-truth loading and inspection

Inspect the actual format of `ground_truth.txt` before parsing it. The expected UBFC-rPPG Dataset 2 format is three rows:

1. PPG waveform samples.
2. Reference heart rate in BPM.
3. Timestamps in seconds.

Verify the row count, numeric values, sample counts, and timestamp ordering. Report unexpected formats clearly rather than silently assuming a layout.

Print the following statistics:

- Number of PPG, heart-rate and timestamp samples.
- Recording duration from timestamps.
- Effective sampling frequency from timestamp differences.
- Minimum, maximum and mean heart rate (BPM).
- Missing or nonfinite values, if any.

Generate and save:

- Ground-truth PPG waveform versus time.
- Ground-truth heart rate versus time.
- A zoomed PPG waveform covering the first 10 seconds, or the available duration if shorter.

Do not filter or alter the original ground-truth measurements.

## 5. Synchronization checks

- Compare video and ground-truth durations and sample counts.
- Inspect timestamp ordering and sampling intervals.
- Account for the distinction between video duration (`frame_count / FPS`) and first-to-last sample span (`(frame_count - 1) / FPS`).
- Report any mismatches or uncertainty. Do not silently truncate, pad, interpolate, or claim synchronization is verified merely because the sample counts match.
- Save video and ground-truth metadata, including discrepancies, in a JSON summary.

Ground truth is strictly for evaluation. Future rPPG extraction must use only the video, never the reference PPG or heart-rate values for signal extraction, region selection or quality scoring.

## 6. Command-line execution

Support a command similar to:

```bash
python main.py --video dataset/subject1/vid.avi --ground-truth dataset/subject1/ground_truth.txt
```

Make input and output paths configurable. Document the actual setup and execution commands in `README.md`.

## 7. Expected outputs

```text
outputs/stage1/
├── frame_01.png
├── frame_02.png
├── frame_03.png
├── frame_04.png
├── frame_05.png
├── ground_truth_ppg.png
├── ground_truth_hr.png
├── ground_truth_ppg_10sec.png
└── metadata_summary.json
```

All plots should have clear titles, labelled axes, and appropriate units. Save the actual results from the supplied files, not illustrative or fabricated data.

## 8. Strict requirements

- Do not modify the original dataset files.
- Do not crop the video or perform face detection.
- Do not use facial landmarks, skin masks, predefined facial ROIs, or deep learning.
- Do not implement superpixel segmentation or temporal propagation yet.
- Do not perform rPPG extraction or heart-rate estimation from video yet.
- Do not apply signal filtering or unnecessary image enhancement.
- Write functional, modular Python code with clear comments and error handling.
- Run the code on the actual dataset and fix detected errors. If the files are missing or unreadable, report the blocker and do not fabricate results.
- Complete only Stage 1.

## 9. Acceptance checklist

- [ ] Both original data files are located and readable.
- [ ] Actual video metadata is printed and saved.
- [ ] Ground-truth format and statistics are verified.
- [ ] Five representative frames are saved (or all available frames if fewer than five).
- [ ] Three ground-truth plots are saved.
- [ ] Duration and sample-count discrepancies are documented.
- [ ] The code runs successfully using the documented command.
- [ ] Original dataset files remain unchanged.

## 10. Final report

After execution, report:

1. Files created or modified.
2. Commands executed and whether they succeeded.
3. Actual video metadata.
4. Actual ground-truth statistics.
5. Generated output paths.
6. Any timing discrepancies, errors, limitations, or unresolved issues.

**Stop here. Do not proceed to Stage 2 (initial whole-frame SLIC superpixel segmentation) until I explicitly request it.**
