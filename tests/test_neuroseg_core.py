import os
import sys

import numpy as np
import pytest
import torch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.hematology import (
    CLINICAL_PRESET_SCENARIOS,
    PATIENT_DEFAULT_PANELS,
    analyze_blood_and_mri_fusion,
    parse_blood_report_text,
)
from backend.volumetry import VolumetricTumorQuantifier
from src.losses import BinaryFocalLoss, DiceFocalLoss, SignedDistanceBoundaryLoss, SoftDiceLoss
from src.multimodal import CrossModalGatedFusionNet


def test_volumetric_quantifier_empty_stack():
    quantifier = VolumetricTumorQuantifier(voxel_x=1.0, voxel_y=1.0, slice_thickness=4.0)
    empty_slices = [np.zeros((32, 32), dtype=np.float32) for _ in range(5)]

    result = quantifier.compute_volume_stack(empty_slices)

    assert result["total_tumor_voxels"] == 0
    assert result["total_volume_cm3"] == 0.0
    assert result["recist_longest_diameter_mm"] == 0.0
    assert result["slices_involved_count"] == 0
    assert result["clinical_urgency"] == "Routine"


def test_volumetric_quantifier_known_lesion_volume():
    quantifier = VolumetricTumorQuantifier(voxel_x=1.0, voxel_y=1.0, slice_thickness=5.0)
    mask = np.zeros((40, 40), dtype=np.float32)
    mask[10:20, 10:20] = 1.0  # 100 pixels -> 100 mm² * 5 mm = 500 mm³ = 0.5 cm³ per slice

    result = quantifier.compute_volume_stack([mask, mask, np.zeros((40, 40), dtype=np.float32)])

    assert result["total_tumor_voxels"] == 200
    assert result["total_volume_mm3"] == pytest.approx(1000.0)
    assert result["total_volume_cm3"] == pytest.approx(1.0)
    assert result["slices_involved_count"] == 2
    assert result["recist_longest_diameter_mm"] > 12.0
    assert result["equivalent_spherical_diameter_mm"] > 0.0


def test_parse_blood_report_text_extracts_biomarkers():
    raw_report = """
    Hemoglobin: 11.2 g/dL
    WBC: 14.5
    ANC: 11.0
    ALC: 1.2
    Platelets: 88
    INR: 1.31
    D-Dimer: 1150
    Sodium: 131
    Glucose: 148
    hs-CRP: 42.5
    LDH: 310
    GFAP: 275
    """
    parsed = parse_blood_report_text(raw_report)

    assert parsed["hemoglobin_g_dl"] == pytest.approx(11.2)
    assert parsed["wbc_10e3_ul"] == pytest.approx(14.5)
    assert parsed["platelets_10e3_ul"] == pytest.approx(88.0)
    assert parsed["inr"] == pytest.approx(1.31)
    assert parsed["sodium_meq_l"] == pytest.approx(131.0)
    assert parsed["crp_mg_l"] == pytest.approx(42.5)
    assert parsed["serum_gfap_pg_ml"] == pytest.approx(275.0)


def test_hematology_tmz_myelosuppression_and_surgical_hold():
    patient = {"patient_id": "TCGA-CS-4941", "volume_cm3": 18.4, "biomarkers": {"idh1": "Mutant"}}
    tmz_preset = next(p for p in CLINICAL_PRESET_SCENARIOS if p["id"] == "tmz_myelosuppression")

    result = analyze_blood_and_mri_fusion(patient, tmz_preset["values"])

    assert result["chemo_safety"]["tmz_dose_pct"] == 0
    assert result["chemo_safety"]["status"] == "critical"
    assert result["surgical_clearance"]["tier"] == "critical"
    assert len(result["surgical_clearance"]["flags"]) >= 1

    probs = [item["probability"] for item in result["multimodal_fusion"]["differential_diagnosis"]]
    assert sum(probs) == pytest.approx(1.0, abs=1e-2)


def test_hematology_baseline_glioma_cleared_for_surgery_and_full_tmz():
    patient = {"patient_id": "TCGA-CS-4941", "volume_cm3": 14.0, "biomarkers": {"idh1": "Mutant"}}
    result = analyze_blood_and_mri_fusion(patient, PATIENT_DEFAULT_PANELS["TCGA-CS-4941"])

    assert result["chemo_safety"]["tmz_dose_pct"] == 100
    assert result["surgical_clearance"]["tier"] == "optimal"
    top_dx = result["multimodal_fusion"]["differential_diagnosis"][0]["condition"]
    assert "Glioma" in top_dx


def test_losses_and_multimodal_fusion_network_forward_pass():
    torch.manual_seed(0)
    targets = torch.zeros((2, 1, 32, 32), dtype=torch.float32)
    targets[:, :, 8:24, 8:24] = 1.0

    good_logits = torch.where(targets > 0.5, torch.tensor(6.0), torch.tensor(-6.0))
    bad_logits = -good_logits

    dice_loss = SoftDiceLoss()
    focal_loss = BinaryFocalLoss()
    sdm_loss = SignedDistanceBoundaryLoss(max_dist_steps=4)
    composite_loss = DiceFocalLoss()

    assert dice_loss(good_logits, targets) < dice_loss(bad_logits, targets)
    assert focal_loss(good_logits, targets) < focal_loss(bad_logits, targets)
    assert torch.isfinite(sdm_loss(good_logits, targets))
    assert torch.isfinite(composite_loss(good_logits, targets))

    net = CrossModalGatedFusionNet(mri_in_dim=8, blood_in_dim=14, embed_dim=64)
    out = net(torch.randn(2, 8), torch.randn(2, 14))
    assert out["high_grade_prob"].shape == (2, 1)
    assert out["differential_probs"].shape == (2, 4)
    assert torch.allclose(out["differential_probs"].sum(dim=-1), torch.ones(2), atol=1e-5)
