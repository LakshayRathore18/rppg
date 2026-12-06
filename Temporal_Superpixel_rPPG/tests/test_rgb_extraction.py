"""Known-pixel arithmetic, alignment, storage and complete-stream failures."""

import argparse
import copy
import csv
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import stage4
from src.label_storage import LabelChunkWriter, sha256_file
from src.rgb_extraction import (OBSERVATION_FIELDS, SOURCE_FIELDS, aligned_observations,
                                iter_metadata_frames, iter_rgb_observations, reduce_rgb)
from src.rgb_diagnostics import availability, summarize_tracks


def fixture(index=0, score=None, spatial_valid=True):
    frame = np.array([[[1, 10, 100], [3, 20, 200]], [[5, 30, 150], [7, 40, 250]]], np.uint8)
    labels = np.array([[7, 7], [1000000007, 1000000007]], np.int32)
    info = {"frame_index": index, "decoder_timestamp_seconds": index/10,
            "nominal_timestamp_seconds": index/10, "fps_metadata": 10., "decoder_backend": "TEST"}
    rows = []
    for local,pid in enumerate((7,1000000007)):
        row = dict.fromkeys(SOURCE_FIELDS, None)
        row.update(frame_index=index, decoder_timestamp_seconds=index/10, nominal_timestamp_seconds=index/10,
            local_id=local, persistent_id=pid, birth_frame=0, birth_timestamp_seconds=0.,
            consecutive_age_frames=index+1, area_pixels=2, centroid_x_pixels=.5, centroid_y_pixels=float(local),
            bbox_x_min_pixels=0, bbox_y_min_pixels=local, bbox_x_max_exclusive_pixels=2,
            bbox_y_max_exclusive_pixels=local+1, predecessor_id=pid if index else None,
            match_status="inherited" if index else "initial", spatial_valid=spatial_valid,
            temporal_match_valid=bool(index), iou=1. if index else None, current_support=1. if index else None,
            previous_support=1. if index else None, motion_median_pixels=0. if index else None,
            fb_error_mean_pixels=0. if index else None, fb_error_median_pixels=0. if index else None,
            valid_flow_coverage=1. if index else None, tracking_confidence=score if index else None)
        rows.append(row)
    return frame, info, (index, labels, index/10, index/10), (index, rows)


def align(data):
    return aligned_observations(*data, (2,2), 10.)


class RGBExtractionTests(unittest.TestCase):
    def test_known_means_channel_order_area_and_absent_ids(self):
        frame, _, record, _ = fixture()
        ids, counts, rgb = reduce_rgb(frame, record[1])
        np.testing.assert_array_equal(ids, [7,1000000007])
        np.testing.assert_array_equal(counts, [2,2])
        np.testing.assert_array_equal(rgb, [[150,15,2],[200,35,6]])
        self.assertEqual(rgb.dtype,np.float64)
        self.assertNotIn(8, ids)

    def test_large_noncontiguous_int64_ids_and_unchanged_readonly_pixels(self):
        frame, _, record, _ = fixture()
        labels = record[1].astype(np.int64)
        labels[labels>7] = 2**50
        original_frame, original_labels = frame.copy(), labels.copy()
        frame.setflags(write=False); labels.setflags(write=False)
        ids, counts, rgb = reduce_rgb(frame[:, ::-1], labels[:, ::-1])
        np.testing.assert_array_equal(ids, [7,2**50])
        np.testing.assert_array_equal(counts,[2,2])
        np.testing.assert_array_equal(rgb, [[150,15,2],[200,35,6]])
        np.testing.assert_array_equal(frame,original_frame)
        np.testing.assert_array_equal(labels,original_labels)

    def test_spatial_mean_validity_is_separate_from_correspondence(self):
        initial = align(fixture(spatial_valid=False))[0]
        self.assertTrue(initial["observation_valid"])
        self.assertFalse(initial["spatial_valid"])
        self.assertFalse(initial["temporal_match_valid"])
        self.assertFalse(initial["correspondence_score_available"])
        self.assertIsNone(initial["tracking_confidence"])
        inherited = align(fixture(1, 0.))[0]
        self.assertTrue(inherited["temporal_match_valid"])
        self.assertTrue(inherited["correspondence_score_available"])
        self.assertEqual(inherited["tracking_confidence"], 0.)
        birth_data = fixture()
        for row in birth_data[3][1]: row["match_status"] = "birth"
        self.assertFalse(align(birth_data)[0]["correspondence_score_available"])

    def test_alignment_failures(self):
        for key, value in (("frame_index",1), ("decoder_timestamp_seconds",.01),
                           ("nominal_timestamp_seconds",.01), ("fps_metadata",11.)):
            data = copy.deepcopy(fixture()); data[1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): align(data)
        for key, value in (("area_pixels",3),("persistent_id",8),("decoder_timestamp_seconds",.1),
                           ("tracking_confidence",1.),("temporal_match_valid",True)):
            data=copy.deepcopy(fixture()); data[3][1][0][key]=value
            with self.subTest(key=key), self.assertRaises(ValueError): align(data)
        data=copy.deepcopy(fixture()); data[3][1].append(data[3][1][0])
        with self.assertRaisesRegex(ValueError,"IDs"): align(data)
        data=list(fixture()); data[2]=(0,np.zeros((1,2),np.int32),0.,0.)
        with self.assertRaisesRegex(ValueError,"dimension"): align(data)
        data=list(fixture()); data[2]=(1,data[2][1],0.,0.)
        with self.assertRaisesRegex(ValueError,"index"): align(data)

    def test_invalid_pixels_and_labels(self):
        frame,_,record,_=fixture()
        for bad_frame,bad_labels in ((frame.astype(float),record[1]),(frame,record[1].astype(float)),
                                      (frame,np.full((2,2),-1,np.int32)),(frame[:,:1],record[1])):
            with self.assertRaises(ValueError): reduce_rgb(bad_frame,bad_labels)

    def test_storage_reload_equality_all_columns_and_nullable_scores(self):
        rows=align(fixture())+align(fixture(1,0.))
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"rgb.csv.gz"
            with gzip.open(path,"wt",newline="",encoding="utf-8") as stream:
                writer=csv.DictWriter(stream,fieldnames=OBSERVATION_FIELDS)
                writer.writeheader(); writer.writerows(rows)
            self.assertEqual(list(iter_rgb_observations(path)),rows)
            metadata=Path(directory)/"metadata.csv"
            with metadata.open("w",newline="",encoding="utf-8") as stream:
                writer=csv.DictWriter(stream,fieldnames=SOURCE_FIELDS)
                writer.writeheader(); writer.writerows([{k:r[k] for k in SOURCE_FIELDS} for r in rows])
            self.assertEqual([i for i,_ in iter_metadata_frames(metadata)],[0,1])

    def test_inclusive_timestamp_spans_and_endpoint_windows(self):
        # Deliberately one sample per second: duration uses endpoint span, not N/FPS.
        traces={}
        life=[]
        for pid, first,last in ((1,0,40),(2,1,21),(3,20,40)):
            traces[pid]=[{"frame_index":i,"decoder_timestamp_seconds":float(i), "nominal_timestamp_seconds":float(i),
                "birth_frame":first,"birth_timestamp_seconds":float(first),"consecutive_age_frames":i-first+1,
                "match_status":"birth" if i==first else "inherited", "area_pixels":1,
                "mean_r":1.,"mean_g":2.,"mean_b":3.,"centroid_x_pixels":0.,"centroid_y_pixels":0.,
                "tracking_confidence":None if i==first else .5} for i in range(first,last+1)]
            life.append({"persistent_id":pid,"birth_frame":first,"last_observed_frame":last,
                         "last_timestamp":last,"observed_consecutive_length":last-first+1,"status":"censored"})
        summary=summarize_tracks(traces,life,True)
        a=availability(summary,traces,41,4)
        self.assertEqual(a["by_minimum_span_seconds"]["20"]["decoder_count"],3)
        self.assertEqual([w["track_count"] for w in a["twenty_second_windows"]],[1,1,2])
        del traces[1][4]
        with self.assertRaisesRegex(ValueError,"gap"): summarize_tracks(traces,life,True)


class RGBPipelineTests(unittest.TestCase):
    def run_fixture(self, directory, frames_override=None, maps_override=None, metadata_override=None):
        root=Path(directory); source=root/"stage3"; source.mkdir()
        video=root/"vid.avi"; video.write_bytes(b"mock decoder source, no real video")
        data=[fixture(),fixture(1,.8)]
        writer=LabelChunkWriter(source/"label_maps",(2,2),chunk_size=2)
        for d in data: writer.append(d[2][1],d[2][0],d[2][2],d[2][3])
        manifest=writer.close()
        lives=[{"persistent_id":pid,"birth_frame":0,"last_observed_frame":1,"last_timestamp":.1,
                "observed_consecutive_length":2,"status":"censored","observed_decoder_span_seconds":.1,
                "mean_tracking_confidence":.8} for pid in (7,1000000007)]
        with (source/"track_lifetimes.csv").open("w",newline="") as stream:
            w=csv.DictWriter(stream,fieldnames=list(lives[0])); w.writeheader(); w.writerows(lives)
        source_summary={"processed_frames":2,"shape":[2,2],"fps_metadata":10.,"backend":"TEST",
                        "persisted_validation":{"observations_checked":4,"tracks_checked":2}}
        args=argparse.Namespace(video=video,stage3=source,output=root/"outputs"/"stage4",max_frames=None,backend="auto")
        frames=frames_override if frames_override is not None else [(d[0],d[1]) for d in data]
        patches=[patch.object(stage4,"PROJECT",root),
                 patch.object(stage4,"validate_provenance",return_value=(source_summary,manifest, {"decoder_timestamps_seconds":[0.,.1]}, {str(video):sha256_file(video)})),
                 patch.object(stage4,"sequential_video_frames",return_value=(r for r in frames)),
                 patch.object(stage4,"iter_metadata_frames",return_value=(r for r in (metadata_override if metadata_override is not None else [d[3] for d in data]))),
                 patch.object(stage4,"save_rgb_plots",return_value=[]),patch.object(stage4,"save_overlay"),
                 patch.object(stage4.cv2,"imwrite",return_value=True)]
        if maps_override is not None: patches.append(patch.object(stage4,"iter_label_maps",return_value=(r for r in maps_override)))
        from contextlib import ExitStack
        with ExitStack() as stack:
            for p in patches: stack.enter_context(p)
            return stage4.run(args)

    def test_complete_extraction_and_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            result=self.run_fixture(directory)
            self.assertEqual((result["frames"],result["observations"],result["distinct_ids"]),(2,4,2))
            self.assertTrue(result["validation"]["stage3_counts_reconciled"])
            self.assertEqual(len(list(iter_rgb_observations(Path(directory)/"outputs"/"stage4"/"rgb_observations.csv.gz"))),4)

    def test_early_or_extra_video_maps_metadata(self):
        data=[fixture(),fixture(1,.8)]
        cases=[{"frames_override":[(data[0][0],data[0][1])]},
               {"frames_override":[(d[0],d[1]) for d in data]+[(data[1][0],data[1][1])]},
               {"maps_override":[data[0][2]]}, {"maps_override":[d[2] for d in data]+[data[1][2]]},
               {"metadata_override":[data[0][3]]}, {"metadata_override":[d[3] for d in data]+[data[1][3]]}]
        for kwargs in cases:
            with self.subTest(kwargs=list(kwargs)), tempfile.TemporaryDirectory() as directory:
                with self.assertRaisesRegex(ValueError,"EOF|Extra"):
                    self.run_fixture(directory,**kwargs)


if __name__ == "__main__":
    unittest.main()
