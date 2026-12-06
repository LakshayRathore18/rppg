import csv
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from src.adaptive_refinement import RefinementConfig, geometry
from src.label_storage import LabelChunkWriter, iter_label_maps
from src.region_tracker import RegionTracker
from src.stage32_diagnostics import StabilityDiagnostics
from src.superpixel_segmentation import connected_label_components
from src.temporal_propagation import warp_persistent_labels
from src.tracking_repair import REPAIRED, SUPPORT, RepairConfig, RepairRefiner, repair_partition, rgb_statistics
from stage3 import CSVStream


class TrackingRepairTests(unittest.TestCase):
    def test_stationary_and_exact_translation_with_large_ids(self):
        pid = np.iinfo(np.int32).max - 1
        labels = np.full((15, 20), pid, np.int32)
        labels[:, :10] = pid - 100
        lab = np.zeros((*labels.shape, 3), np.float32)
        for dx in (0, 2, -1):
            flows = np.zeros((*labels.shape, 2), np.float32)
            flows[..., 0] = dx
            warp = warp_persistent_labels(labels, flows, -flows, keep_source_indices=True)
            iy, ix = warp.source_indices
            np.testing.assert_array_equal(warp.labels[warp.valid], labels[iy[warp.valid], ix[warp.valid]])
            result = repair_partition(warp.labels, warp.valid, lab)
            self.assertEqual(result.repaired_holes, int(dx == -1))
            self.assertFalse(np.any(result.repaired & result.core))
            self.assertEqual(result.core.sum(), (20 - abs(dx)) * 15)
            self.assertEqual(connected_label_components(result.labels)[1]["regions_added_by_component_split"], 0)

    def test_small_holes_repair_only_for_unambiguous_compatible_boundary(self):
        labels = np.zeros((16, 18), np.int32)
        labels[:, 9:] = 34
        valid = np.ones(labels.shape, bool)
        valid[2:4, 4:6] = valid[7, 8:10] = valid[10, 4] = False
        lab = np.zeros((*labels.shape, 3), np.float32)
        lab[10, 4] = 100
        result = repair_partition(labels, valid, lab)
        self.assertEqual(result.small_holes, 3)
        self.assertEqual(result.repaired_holes, 1)
        self.assertTrue(result.repaired[2:4, 4:6].all())
        self.assertTrue(result.unresolved[7, 8:10].all())
        self.assertTrue(result.unresolved[10, 4])
        self.assertFalse(np.any(result.core & ~valid))

    def test_large_disocclusion_stays_spatial_only(self):
        labels = np.ones((12, 12), np.int32)
        valid = np.ones(labels.shape, bool)
        valid[2:7, 2:7] = False
        lab = np.zeros((*labels.shape, 3), np.float32)
        result = repair_partition(labels, valid, lab)
        self.assertEqual(result.small_holes, 0)
        self.assertEqual(int(result.unresolved.sum()), 25)
        self.assertEqual(np.unique(result.labels).size, 2)

    def test_split_disappearance_and_no_retired_identity_reconnection(self):
        local = np.zeros((16, 20), np.int32)
        local[1:, 8:12] = 1
        self.assertEqual(connected_label_components(local)[1]["regions_added_by_component_split"], 0)
        pid = 2**30
        tracker = RegionTracker()
        ids, _, _ = tracker.initialize(local, geometry(local), initial_ids=[pid, pid+1])
        frame = np.zeros((*local.shape, 3), np.uint8)
        flow = np.zeros((*local.shape, 2), np.float32)
        warp = warp_persistent_labels(ids, flow, flow)
        warp.valid[0, 8:12] = False
        warp.labels[0, 8:12] = -1
        refiner = RepairRefiner(RefinementConfig(max_rejected_fraction=.9), RepairConfig())
        refiner.observe(frame, ids)
        new, regions, gated, reasons = refiner.refine(frame, frame, ids, warp, flow, 1)
        self.assertFalse(reasons)
        self.assertEqual(refiner.partition.detached_components, 1)
        first, rows, _, _ = tracker.update(new, regions, gated, 1, 1, 1)
        self.assertEqual(sum(r["persistent_id"] == pid for r in rows), 1)
        self.assertTrue((first[:, 12:] != pid).all())
        hidden_warp = warp_persistent_labels(first, flow, flow)
        hidden_warp.valid[first == pid] = False
        hidden_warp.labels[~hidden_warp.valid] = -1
        second, _, events, _ = tracker.update(new, regions, hidden_warp, 2, 2, 2)
        self.assertTrue(any(e["event"] == "retirement" and e["persistent_id"] == pid for e in events))
        visible = warp_persistent_labels(second, flow, flow)
        third, _, _, _ = tracker.update(new, regions, visible, 3, 3, 3)
        self.assertFalse((third == pid).any())
        self.assertEqual(connected_label_components(third)[1]["regions_added_by_component_split"], 0)

    def test_moving_textured_region_recovers_subtle_modulation_in_supported_means(self):
        config = RepairConfig()
        raw_trace, supported_trace = [], []
        texture = np.tile(np.arange(16, dtype=np.uint8), (16, 1))
        modulation = np.array([0, 2, 4, 2, 0])
        previous_ids = np.zeros((28, 42), np.int32)
        previous_ids[5:21, 2:18] = 1
        for t, level in enumerate(modulation):
            local = np.zeros((28, 42), np.int32)
            start = 3 + t
            local[5:21, start:start+16] = 1
            artifact_width = (1, 3, 0, 4, 1)[t]
            local[5:21, start+16:start+16+artifact_width] = 1
            bgr = np.zeros((*local.shape, 3), np.uint8)
            bgr[..., 2] = 184
            bgr[5:21, start:start+16, 2] = 84 + texture + level
            flow = np.zeros((*local.shape, 2), np.float32)
            flow[..., 0] = 1
            backward = -flow
            # Model disoccluded spill as an inconsistent inverse motion field.
            backward[5:21, start+16:start+16+artifact_width, 0] = 3
            warp = warp_persistent_labels(previous_ids, flow, backward)
            support = warp.valid & (warp.labels == 1) & (local == 1)
            previous_ids = local
            raw, trusted, count, _, eligible = rgb_statistics(bgr, local, support, np.bincount(local.ravel()), config)
            self.assertTrue(eligible[1])
            self.assertEqual(count[1], 256)
            self.assertTrue(np.isnan(trusted[0]).all())
            raw_trace.append(raw[1, 0])
            supported_trace.append(trusted[1, 0])
        np.testing.assert_array_equal(supported_trace, 91.5 + modulation)
        self.assertGreater(np.max(np.abs(np.array(raw_trace) - supported_trace)), 10)

    def test_repair_flags_rgb_and_geometry_roundtrip_exact(self):
        config = RepairConfig()
        refinement = RefinementConfig()
        local = np.zeros((480, 640), np.int32)
        local[:, 320:] = 1
        frame = np.full((*local.shape, 3), [19, 51, 90], np.uint8)
        tracker = RegionTracker()
        ids, rows, _ = tracker.initialize(local, geometry(local))
        flow = np.zeros((*local.shape, 2), np.float32)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            audit = StabilityDiagnostics(config, set())
            audit.start(root, refinement, "propagation_repair")
            audit.refiner.observe(frame, ids)
            writers = [LabelChunkWriter(root / name, local.shape, chunk_size=2)
                       for name in ("label_maps", "validity_maps")]
            with (root / "region_tracking_metadata.csv").open("w", newline="", encoding="utf-8") as stream:
                table = CSVStream(stream)
                for index in range(3):
                    raw = gated = None
                    candidates = []
                    matched = np.zeros(local.shape, bool)
                    if index:
                        raw = warp_persistent_labels(ids, flow, flow, keep_source_indices=True)
                        if index == 1:
                            raw.valid[30, 30] = False
                            raw.labels[30, 30] = -1
                        partition, regions, gated, _ = audit.partition(frame, frame, ids, raw, flow, index)
                        ids, rows, _, candidates = tracker.update(partition, regions, gated, index, index, index)
                        matched = gated.valid & (gated.labels == ids)
                    else:
                        partition = local
                    mask, _ = audit.observe(frame, partition, ids, matched, rows, candidates, index, index, index, index, gated)
                    if index:
                        self.assertFalse(mask[30, 30])
                    for item in rows:
                        table.write(item)
                    for writer, data in zip(writers, (ids, mask.astype(np.int32)), strict=True):
                        writer.append(data, index, index, index)
            for writer in writers:
                writer.close()
            audit.close()
            self.assertTrue(audit.validate()["passed"])
            saved = list(iter_label_maps(root / "support_flags"))
            self.assertTrue(saved[1][1][30, 30] & REPAIRED)
            self.assertFalse(saved[1][1][30, 30] & SUPPORT)
            with (root / "region_tracking_metadata.csv").open(newline="", encoding="utf-8") as stream:
                observations = list(csv.DictReader(stream))
            self.assertEqual(observations[0]["supported_mean_r"], "")
            self.assertEqual(float(observations[2]["supported_mean_r"]), 90.0)
            self.assertEqual(float(observations[2]["full_mean_b"]), 19.0)
