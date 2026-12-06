"""Known-flow/lifecycle fixtures plus an actually estimated translated-video test."""

from contextlib import closing
from pathlib import Path
import csv
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.label_storage import LabelChunkWriter, iter_label_maps
from src.region_tracker import MatchConfig, RegionTracker, associate_regions
from src.superpixel_segmentation import region_metadata, segment_frame
from src.temporal_propagation import FlowConfig, estimate_bidirectional, warp_persistent_labels
from src.tracking_visualization import persistent_colours, tracking_overlay
from src.tracking_analysis import enrich_frame_metrics, validate_persisted_tracking
from src.video_loader import sequential_video_frames


def spatial(labels):
    return region_metadata(np.zeros((*labels.shape, 3), np.uint8), labels)[0]


def zero_warp(ids):
    flow = np.zeros((*ids.shape, 2), np.float32)
    return warp_persistent_labels(ids, flow, flow)


class TemporalTrackingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = cv2.getNumThreads()
        cv2.setNumThreads(1)

    @classmethod
    def tearDownClass(cls):
        cv2.setNumThreads(cls.threads)

    def test_identity_and_large_integer_ids(self):
        ids = np.array([[70001, 70001, 120000], [70001, 120000, 120000]], np.int32)
        result = zero_warp(ids)
        np.testing.assert_array_equal(result.labels, ids)
        self.assertTrue(result.valid.all())
        self.assertEqual(result.labels.dtype, np.int32)
        self.assertTrue(np.all(result.fb_error == 0))

    def test_known_translation_direction_border_and_nearest_neighbour(self):
        ids = np.tile(np.arange(10, dtype=np.int32) + 70000, (6, 1))
        forward = np.zeros((6, 10, 2), np.float32); forward[:, :, 0] = 2
        backward = -forward
        result = warp_persistent_labels(ids, forward, backward)
        self.assertTrue(np.all(result.labels[:, :2] == -1))
        np.testing.assert_array_equal(result.labels[:, 2:], ids[:, :-2])
        forward[:, :, 0] = .6; backward = -forward
        result = warp_persistent_labels(ids, forward, backward)
        self.assertEqual(result.labels[2, 3], ids[2, 2])
        self.assertIn(result.labels[2, 3], ids)
        forward[:, :, 0] = .5; backward = -forward
        result = warp_persistent_labels(ids, forward, backward)
        self.assertEqual(result.labels[2, 3], ids[2, 3])  # half-up tie

    def test_forward_backward_rejection_and_nonfinite_flow(self):
        ids = np.zeros((12, 20), np.int32)
        f = np.zeros((12, 20, 2), np.float32); b = f.copy()
        f[:, :, 0] = 2
        bad = warp_persistent_labels(ids, f, b, 1.5)
        self.assertFalse(bad.valid.any())
        f[:] = 0; f[4, 5] = np.nan; b[2, 3] = np.inf
        result = warp_persistent_labels(ids, f, b)
        self.assertFalse(result.valid[4, 5]); self.assertFalse(result.valid[2, 3])
        self.assertTrue(np.all(result.labels[~result.valid] == -1))
        b[:] = -1000
        self.assertFalse(warp_persistent_labels(ids, f, b).valid.any())

    def test_bilinear_forward_vectors_but_integer_labels(self):
        ids = np.tile(np.array([90000, 90001, 90002, 90003], np.int32), (4, 1))
        f = np.zeros((4, 4, 2), np.float32); b = f.copy()
        f[:, :, 0] = np.array([0, 1, 2, 3])
        b[:, :, 0] = -.5
        result = warp_persistent_labels(ids, f, b, 0)
        self.assertTrue(result.valid[2, 1])  # F(.5)=.5 cancels -.5
        self.assertEqual(result.labels[2, 1], 90001)
        self.assertFalse(result.valid[2, 2])

    def test_stationary_permuted_local_ids_preserve_id_and_age(self):
        labels = np.zeros((12, 20), np.int32); labels[:, 10:] = 1
        tracker = RegionTracker()
        ids, rows, _ = tracker.initialize(labels, spatial(labels), initial_ids=[70001, 90002])
        self.assertTrue(all(row["iou"] is None and row["tracking_confidence"] is None for row in rows))
        self.assertTrue(all(not row["temporal_match_valid"] for row in rows))
        current = 1 - labels
        result, rows, _, candidates = tracker.update(current, spatial(current), zero_warp(ids), 1, .1, .1)
        np.testing.assert_array_equal(result, ids)
        self.assertTrue(all(row["consecutive_age_frames"] == 2 for row in rows))
        self.assertTrue(all(row["iou"] == 1 and row["tracking_confidence"] == 1 for row in rows))
        self.assertEqual(sum(row["accepted"] for row in candidates), 2)

    def test_inclusive_gates_and_no_second_candidate_margin(self):
        labels = np.zeros((2, 5), np.int32)
        ids = np.full((2, 5), 100000, np.int32)
        warped = zero_warp(ids)
        warped.valid.ravel()[6:] = False; warped.labels.ravel()[6:] = -1
        config = MatchConfig(.6, .6, 1.0, .6, 1.0)
        accepted, rows, _, _ = associate_regions(labels, warped, config)
        self.assertEqual(accepted[0]["previous_id"], 100000)
        self.assertIsNone(rows[0]["current_margin"])
        rejected = associate_regions(labels, warped, MatchConfig(.6, .6, 1, .6001))[0]
        self.assertFalse(rejected)

    def test_margin_boundary_and_ambiguity(self):
        current = np.zeros((10, 10), np.int32)
        previous = np.zeros((10, 10), np.int32); previous[:, 6:] = 1
        accepted = associate_regions(current, zero_warp(previous), MatchConfig(.3, .3, .3, .6, .2))[0]
        self.assertEqual(accepted[0]["previous_id"], 0)
        accepted, candidates, _, events = associate_regions(current, zero_warp(previous), MatchConfig(.3, .3, .3, .6, .2001))
        self.assertFalse(accepted)
        self.assertTrue(any(event["event"] == "ambiguity" for event in events))
        self.assertTrue(any("ambiguous" in row["reason"] for row in candidates))

    def test_split_at_most_one_child_inherits(self):
        previous = np.zeros((10, 10), np.int32)
        current = previous.copy(); current[:, 6:] = 1
        tracker = RegionTracker()
        ids, _, _ = tracker.initialize(previous, spatial(previous))
        result, rows, events, _ = tracker.update(current, spatial(current), zero_warp(ids), 1, .1, .1)
        self.assertEqual(rows[0]["persistent_id"], 0)
        self.assertEqual(rows[1]["persistent_id"], 1)
        self.assertEqual(rows[1]["match_status"], "birth")
        self.assertTrue(any(event["event"] == "potential_split" for event in events))
        self.assertEqual(np.unique(result).size, 2)

    def test_merge_at_most_one_predecessor_survives(self):
        previous = np.zeros((10, 10), np.int32); previous[:, 6:] = 1
        current = np.zeros_like(previous)
        tracker = RegionTracker(); ids, _, _ = tracker.initialize(previous, spatial(previous))
        result, rows, events, _ = tracker.update(current, spatial(current), zero_warp(ids), 1, .1, .1)
        self.assertTrue(np.all(result == 0)); self.assertEqual(rows[0]["persistent_id"], 0)
        self.assertEqual(tracker.tracks[1]["status"], "retired")
        self.assertTrue(any(event["event"] == "potential_merge" for event in events))

    def test_exact_tie_rejected_even_with_zero_margin(self):
        initial = np.zeros((10, 10), np.int32)
        current = initial.copy(); current[:, 5:] = 1
        tracker = RegionTracker(MatchConfig(ambiguity_margin=0))
        ids, _, _ = tracker.initialize(initial, spatial(initial))
        result, rows, events, _ = tracker.update(current, spatial(current), zero_warp(ids), 1, .1, .1)
        self.assertEqual(set(np.unique(result)), {1, 2})
        self.assertTrue(all(row["match_status"] == "birth" for row in rows))
        self.assertEqual(tracker.tracks[0]["status"], "retired")
        self.assertTrue(any(event["event"] == "ambiguity" for event in events))

    def test_disappearance_birth_and_no_reuse_or_gap_filling(self):
        labels = np.zeros((10, 10), np.int32)
        tracker = RegionTracker(); ids, _, _ = tracker.initialize(labels, spatial(labels))
        warp = zero_warp(ids); warp.valid[:] = False; warp.labels[:] = -1
        ids, rows, _, _ = tracker.update(labels, spatial(labels), warp, 1, .1, .1)
        self.assertTrue(np.all(ids == 1)); self.assertEqual(tracker.tracks[0]["status"], "retired")
        ids, rows, _, _ = tracker.update(labels, spatial(labels), zero_warp(ids), 2, .2, .2)
        self.assertTrue(np.all(ids == 1)); self.assertEqual(rows[0]["consecutive_age_frames"], 2)
        lives = tracker.lifetimes()
        self.assertEqual(lives[0]["observed_consecutive_length"], 1)
        self.assertEqual(lives[1]["observed_consecutive_length"], 2)
        self.assertEqual(lives[1]["status"], "censored")
        self.assertAlmostEqual(lives[1]["observed_nominal_span_seconds"], .1)
        with self.assertRaisesRegex(ValueError, "consecutive"):
            tracker.update(labels, spatial(labels), zero_warp(ids), 4, .4, .4)

    def test_known_mask_translation_recovers_inherited_ids(self):
        labels = np.zeros((20, 40), np.int32); labels[:, 20:] = 1
        tracker = RegionTracker(); ids, _, _ = tracker.initialize(labels, spatial(labels), initial_ids=[80000, 90000])
        current = np.zeros_like(labels); current[:, 22:] = 1
        f = np.zeros((20, 40, 2), np.float32); f[:, :, 0] = 2
        result, rows, _, _ = tracker.update(current, spatial(current), warp_persistent_labels(ids, f, -f), 1, .1, .1)
        self.assertTrue(all(row["match_status"] == "inherited" for row in rows))
        self.assertTrue(np.all(result[:, :22] == 80000)); self.assertTrue(np.all(result[:, 22:] == 90000))

    def test_chunk_pixel_exact_large_ids_and_frame_coverage(self):
        with tempfile.TemporaryDirectory() as folder:
            writer = LabelChunkWriter(folder, (3, 4), 2)
            expected = []
            for i in range(5):
                labels = np.full((3, 4), 100000 + i, np.int32); expected.append(labels)
                writer.append(labels, i, i * .1, i * .1)
            manifest = writer.close()
            self.assertEqual(len(manifest["chunks"]), 3)
            self.assertTrue(manifest["all_chunks_pixel_exact_reload"])
            for i, labels, decoder, nominal in iter_label_maps(folder):
                np.testing.assert_array_equal(labels, expected[i]); self.assertAlmostEqual(decoder, i * .1)
            with self.assertRaises(ValueError):
                LabelChunkWriter(folder, (3, 4), 2)

    def test_estimated_farneback_on_known_textured_translation(self):
        rng = np.random.default_rng(100)
        previous = rng.integers(0, 256, (96, 128, 3), dtype=np.uint8)
        current = cv2.warpAffine(previous, np.float32([[1,0,1],[0,1,0]]), (128,96), borderMode=cv2.BORDER_REFLECT)
        original = previous.copy()
        forward, backward = estimate_bidirectional(previous, current)
        self.assertAlmostEqual(float(np.median(forward[15:-15,15:-15,0])), 1, delta=.15)
        self.assertAlmostEqual(float(np.median(backward[15:-15,15:-15,0])), -1, delta=.15)
        result = warp_persistent_labels(np.zeros((96,128),np.int32), forward, backward)
        self.assertGreater(result.valid.mean(), .8)
        np.testing.assert_array_equal(previous, original)

    def test_end_to_end_translated_textured_video(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"translated.avi"
            rng = np.random.default_rng(19)
            texture = rng.integers(0,256,(96,128,3),dtype=np.uint8)
            writer = cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*"MJPG"),10,(128,96))
            self.assertTrue(writer.isOpened())
            try:
                for index in range(8):
                    writer.write(cv2.warpAffine(texture,np.float32([[1,0,index],[0,1,0]]),(128,96),borderMode=cv2.BORDER_REFLECT))
            finally:
                writer.release()
            tracker = RegionTracker(); storage = LabelChunkWriter(Path(folder)/"label_maps", (96,128),3)
            previous = ids = None; stored = []; inherited = []; metadata_rows = []; frame_metrics = []
            with closing(sequential_video_frames(path, expected_count=8)) as frames:
                for frame, info in frames:
                    original = frame.copy(); result = segment_frame(frame,target_count=16)
                    i = info["frame_index"]; t = info["decoder_timestamp_seconds"]
                    if i == 0:
                        ids, rows, _ = tracker.initialize(result.labels,result.regions,t,t)
                    else:
                        f,b = estimate_bidirectional(previous,frame)
                        ids, rows, _, _ = tracker.update(result.labels,result.regions,warp_persistent_labels(ids,f,b),i,t,t)
                        inherited.append(sum(row["match_status"] == "inherited" for row in rows)/len(rows))
                    self.assertEqual(sum(row["area_pixels"] for row in rows), 96*128)
                    metadata_rows.extend(rows); frame_metrics.append({"active_count": len(rows)})
                    self.assertEqual(np.unique(ids).size,len(rows)); self.assertEqual(ids.dtype,np.int32)
                    overlay = tracking_overlay(frame,ids,rows,i,t)
                    self.assertEqual(overlay.shape,frame.shape); np.testing.assert_array_equal(frame,original)
                    storage.append(ids,i,t,t); stored.append(ids.copy()); previous = frame
            storage.close()
            self.assertEqual(len(stored),8)
            self.assertGreater(np.mean(inherited),.5)
            self.assertGreaterEqual(max(row["observed_consecutive_length"] for row in tracker.lifetimes()),4)
            for i, labels, _, _ in iter_label_maps(Path(folder)/"label_maps"):
                np.testing.assert_array_equal(labels,stored[i])
            with (Path(folder)/"region_tracking_metadata.csv").open("w",newline="",encoding="utf-8") as stream:
                writer = csv.DictWriter(stream,fieldnames=list(metadata_rows[0])); writer.writeheader(); writer.writerows(metadata_rows)
            audit = validate_persisted_tracking(Path(folder),tracker.lifetimes(),frame_metrics)
            self.assertTrue(audit["passed"]); self.assertEqual(audit["frames_checked"],8)

    def test_fixed_cosmetic_colours_and_invalid_parameters(self):
        np.testing.assert_array_equal(persistent_colours([1,90000])[1],persistent_colours([90000])[0])
        for config in (FlowConfig(pyr_scale=1),FlowConfig(levels=0),FlowConfig(fb_threshold_pixels=-1),
                       FlowConfig(poly_n=3),FlowConfig(poly_sigma=float("nan"))):
            with self.assertRaises(ValueError): config.validate()
        for config in (MatchConfig(min_iou=-1),MatchConfig(ambiguity_margin=2),MatchConfig(event_min_pixels=0)):
            with self.assertRaises(ValueError): config.validate()
        with self.assertRaises(ValueError):
            warp_persistent_labels(np.zeros((4,4),np.uint8),np.zeros((4,4,2),np.float32),np.zeros((4,4,2),np.float32))

    def test_stream_rejects_premature_read_and_releases_capture(self):
        class Capture:
            index = 0
            released = False
            def get(self, prop):
                return {cv2.CAP_PROP_FPS: 30, cv2.CAP_PROP_FRAME_COUNT: 2,
                        cv2.CAP_PROP_POS_MSEC: max(0,self.index-1)*1000/30}.get(prop,0)
            def getBackendName(self): return "TEST"
            def release(self): self.released = True
            def read(self):
                self.index += 1
                return (True,np.zeros((4,4,3),np.uint8)) if self.index == 1 else (False,None)
        cap = Capture()
        with patch("src.video_loader._open_video",return_value=cap):
            with self.assertRaisesRegex(ValueError,"Read failed after 1 frames"):
                list(sequential_video_frames(Path("synthetic"),expected_count=2))
        self.assertTrue(cap.released)

    def test_accepted_frame_aggregation_keeps_initial_metrics_unavailable(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            rows = [{"frame_index":0,"match_status":"initial","iou":None,"current_support":None,
                     "previous_support":None,"valid_flow_coverage":None,"tracking_confidence":None},
                    {"frame_index":1,"match_status":"inherited","iou":.6,"current_support":.7,
                     "previous_support":.8,"valid_flow_coverage":1,"tracking_confidence":.42},
                    {"frame_index":1,"match_status":"inherited","iou":.8,"current_support":.9,
                     "previous_support":1,"valid_flow_coverage":.8,"tracking_confidence":.576}]
            with (output/"region_tracking_metadata.csv").open("w",newline="") as stream:
                writer=csv.DictWriter(stream,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
            with (output/"frame_tracking_metrics.csv").open("w",newline="") as stream:
                writer=csv.DictWriter(stream,fieldnames=["frame_index"]); writer.writeheader(); writer.writerows([{"frame_index":0},{"frame_index":1}])
            self.assertEqual(enrich_frame_metrics(output),2)
            with (output/"frame_tracking_metrics.csv").open(newline="") as stream:
                result=list(csv.DictReader(stream))
            self.assertEqual(result[0]["accepted_iou_mean"],"")
            self.assertAlmostEqual(float(result[1]["accepted_iou_mean"]),.7)
            self.assertAlmostEqual(float(result[1]["accepted_current_support_mean"]),.8)
            self.assertAlmostEqual(float(result[1]["accepted_previous_support_mean"]),.9)

    def test_stream_rejects_duplicate_or_mismatched_raw_timestamps(self):
        class Capture:
            def __init__(self,duplicate): self.index=0; self.duplicate=duplicate; self.released=False
            def get(self,prop):
                return {cv2.CAP_PROP_FPS:30,cv2.CAP_PROP_FRAME_COUNT:2,
                        cv2.CAP_PROP_POS_MSEC:0 if self.duplicate else max(0,self.index-1)*1000/30}.get(prop,0)
            def getBackendName(self): return "TEST"
            def release(self): self.released=True
            def read(self):
                self.index+=1
                return (True,np.zeros((4,4,3),np.uint8)) if self.index<=2 else (False,None)
        for duplicate,message in ((True,"unordered"),(False,"differs from Stage 1")):
            cap=Capture(duplicate)
            with patch("src.video_loader._open_video",return_value=cap):
                with self.assertRaisesRegex(ValueError,message):
                    list(sequential_video_frames(Path("synthetic"),expected_count=2,expected_timestamps=[0,.04]))
            self.assertTrue(cap.released)


if __name__ == "__main__":
    unittest.main()
