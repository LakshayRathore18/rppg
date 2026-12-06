# Stage 11 verification report

**Blocked at detector preflight.** The required `.venv-cuda` interpreter imports OpenCV 5.1.0, which exposes neither `cv2.CascadeClassifier` nor `cv2.data`. Copies of the requested Haar XML exist in the alternate workspace environment and OpenCV source tree. The required Python binding cannot instantiate the classifier. Stage 11 section 2 directs the experiment to stop at this point. Continuing requires an explicitly approved compatible detector environment or a protocol change.

## Checks completed

- The source AVI SHA-256 matched the recorded Stage 1 and Stage 4 digests. Their metadata agree on MSMF, 640?480, 1,368 frames, 29.609362 FPS and a decoder span of 46.1678303 s. This verifies source identity and the recorded clock. Stage 11 stopped before a video decode, so pixel equivalence, EOF and ROI placement remain untested.
- The stored decoder clock and the nominal clock gave the same exact frame sets for every planned window.

| Window (s) | First frame | Last frame | Frames |
|---|---:|---:|---:|
| [0, 20) | 0 | 592 | 593 |
| [10, 30) | 297 | 888 | 592 |
| [20, 40) | 593 | 1184 | 592 |

The final 183 frames lie outside the planned grid. Stages 6, 8 and 9 identify the existing method as the original CPU Stage 3 tracking run. All 33 checked manifest digests matched, including the frozen Stage 9 HR table. All 85 hashed inputs and source files had identical digests before and after regression testing.

## Environment and regressions

- Python 3.13.13, OpenCV 5.1.0, NumPy 2.5.5, SciPy 1.18.1, Matplotlib 3.11.2.
- Windows-11-10.0.26300-SP0, Intel64 Family 6 Model 151 Stepping 2, GenuineIntel.
- Preflight took 2.370 s. The regression process took 10.579 s. All 117 tests passed. Ran 117 tests in 6.963s.

```powershell
..\.venv-cuda\Scripts\python.exe -B -m unittest discover -s tests -v
```

## Pending

The detector smoke test, ROI extraction, baseline predictions, prediction freeze, reference evaluation, comparison tables and plots are pending. The reference file and Stage 10 evaluation tables were unopened during these checks. The optional selected and retained superpixel overlays were omitted because they are post-freeze diagnostics. Stage 11 produced no comparison evidence for Stage 12.

[Preflight manifest](stage11_summary.json) ? [Full test log](test_results.txt)
