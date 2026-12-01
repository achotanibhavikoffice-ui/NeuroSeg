# NeuroSeg System Architecture

NeuroSeg combines 3D axial T2-FLAIR MRI segmentation, Bayesian epistemic uncertainty estimation, and peripheral blood / liquid-biopsy biomarker fusion into a clinical neuro-oncology research PACS workspace.

## High-Level Architecture

```mermaid
flowchart TB
    subgraph Client["React 18 + TypeScript PACS Workspace (frontend/)"]
        UI[Cohort Triage Table & 6-Layer MRI Viewer]
        LAB[Neuro-Hematology & Liquid Biopsy Panel]
        RPT[ACR/RSNA Radiology Report Drawer]
    end

    subgraph API["FastAPI Clinical Inference Server (backend/app.py)"]
        SEG[Segmentation & Grad-CAM++ Service]
        VOL[VolumetricTumorQuantifier<br/>backend/volumetry.py]
        HEM[Neuro-Hematology & CTCAE v5.0 Engine<br/>backend/hematology.py]
        GEN[RadiologyReportGenerator<br/>backend/report_generator.py]
    end

    subgraph Models["PyTorch Deep Learning Core (src/)"]
        UNET[Spectral-Transformer AttentionUNet<br/>src/model.py]
        UNC[Bayesian MC-Dropout Uncertainty<br/>src/uncertainty.py]
        LOSS[Tri-Composite Loss: Dice + Focal + SDM<br/>src/losses.py]
        GMU[CrossModalGatedFusionNet<br/>src/multimodal.py]
    end

    UI <-->|REST / JSON| SEG
    UI <-->|Axial Masks| VOL
    LAB <-->|12 Blood Biomarkers + NLR/SII| HEM
    RPT <-->|Structured Findings| GEN

    SEG --> UNET
    SEG --> UNC
    UNET -.-> LOSS
    HEM --> GMU
    VOL -->|Volume cm³, RECIST 1.1, WHO Tier| HEM
```

## Module Breakdown

| Module | Path | Responsibility |
|---|---|---|
| **Segmentation Backbone** | `src/model.py` | 4-stage Spectral-Transformer `AttentionUNet` with bi-hemispheric asymmetry features |
| **Loss & Clinical Metrics** | `src/losses.py` | `SoftDiceLoss`, `BinaryFocalLoss`, `SignedDistanceBoundaryLoss`, HD95 (mm), and ECE |
| **Epistemic Uncertainty** | `src/uncertainty.py` | Monte-Carlo Dropout voxel-wise variance halos |
| **Explainability** | `src/gradcam.py` | `SegmentationGradCAMPlusPlus` spatial saliency overlays |
| **Multimodal Fusion** | `src/multimodal.py` | `TabularBiomarkerEncoder` + `CrossModalGatedFusionUnit` (GMU) |
| **Volumetric Engine** | `backend/volumetry.py` | 3D volume (cm³/mm³), RECIST 1.1 max Feret diameter, equivalent spherical diameter |
| **Clinical Safety Engine** | `backend/hematology.py` | NLR/SII indices, CTCAE v5.0 TMZ dose gating, Pre-Craniotomy clearance audit, regex lab parser |
| **Report Engine** | `backend/report_generator.py` | Structured ACR/RSNA narrative report generation with offline deterministic fallback |
| **Frontend Workspace** | `frontend/src/` | Interactive React + TypeScript + Tailwind clinical triage and PACS visualization UI |
