# Paper evaluation scripts

These scripts produce every number in the iBiomarker conference paper. Run all commands from the repository root. The scripts expect the repository to be checked out as `biomarker_identifier` (the default clone name); if you run them from a different location, set `BIOMARKER_IDENTIFIER_ROOT` to the repository path. Install the pinned versions in `requirements-paper.txt` to reproduce the reported numbers exactly.

| Script | Purpose |
|--------|---------|
| `fetch_tcga_brca_er.py` | Builds the TCGA-BRCA ER cohort from the GDC API: primary tumors only, one file per case, ER from the clinical XML; writes `expression.tsv`, `labels_er.tsv`, `genes.tsv`, `files_manifest.tsv`, `dataset_meta.json` |
| `paper_pipeline.py` | Shared protocol: split, training-only variance filter and scaler, five selectors and their rank-sum consensus, fixed-hyperparameter classifiers, bootstrap/McNemar helpers |
| `reproduce.py` | Held-out evaluation of the main model and 27 baselines on the same split, in-fold cross-validation, permutation test, selection stability, timing; writes `paper_run_*.json` and `paper_run_*_configs.tsv` |
| `validation_466_explainability.py` | Rebuilds the same main model, TreeSHAP on held-out samples, Enrichr ORA on the selected genes; writes `validation466_shap_pathway_*.json` and the frozen preprocessing state (the name is kept from an earlier cohort) |
| `federated_sim.py` | FedAvg vs. FedProx with identical local objectives (logistic regression) on synthetic IID and label-skewed partitions; convergence only, no privacy evaluation; `federated_sim_*.json` |
| `external_validation.py` | Software check on the scikit-learn Wisconsin breast cancer data (not an external validation of the ER model) |
| `figures.py` | Plots from the latest JSON files into `docs/conference_paper/figures/` |
| `run_all.py` | Chains reproduce, federated_sim, external_validation, figures |
| `frozen_preprocessing.py` | Applies the trained gene set and training statistics to another cohort |
| `metabric_cross_cohort.py`, `robustness_compare.py` | Exploratory; not used for the reported results |
| `_manifest.py` | Environment metadata, git commit and a SHA-256 of every script |

## Evaluation protocol

Everything that learns from data is fit on training samples only.

1. Stratified 80/20 train/test split (seed 42). The test set is scored once.
2. Variance filter: top 5,000 genes by variance across the training samples (on the log2(TPM + 1) scale), then `StandardScaler` fit on the training samples.
3. Feature selection on the standardized training data. Main model: mutual information, top 50. Baselines: ANOVA F, chi-squared, random-forest importance, L1 logistic regression, the rank-sum consensus of all five, and no supervised selection (all 5,000 genes).
4. Classifiers with fixed hyperparameters (nothing is tuned on these data): logistic regression, random forest, XGBoost, and their soft-voting ensemble (the main model).
5. Cross-validation (5-fold, stratified) runs inside the training partition, refitting steps 2-4 in every fold. It is not nested because there is no tuning.
6. Held-out uncertainty: 1,000 class-stratified bootstrap resamples of the test set, shared by all configurations, give percentile 95% intervals for each AUC and for each difference from the main model. McNemar's exact test compares errors at the 0.5 threshold.
7. Permutation test: 500 permutations of the training labels; selection and ensemble are refit on each; p = (1 + #null AUC >= observed) / 501, so the smallest attainable value is 1/501.
8. Stability: 20 class-stratified 80% subsamples of the training partition, steps 2-3 refit on each, mean pairwise Jaccard of the top-50 sets per selector.

The fetch step applies only per-sample or annotation-based operations (primary-tumor filter, protein-coding genes from the GENCODE annotation in the files, log2(TPM + 1)) plus removal of genes that are constant across the whole cohort, which cannot change the training-only variance filter.

## Reproducing the reported results

```bash
python -m venv .venv-paper
.venv-paper/bin/python -m pip install -r scripts/paper/requirements-paper.txt   # Windows: .venv-paper\Scripts\python
PY=.venv-paper/bin/python
D=data/paper_datasets/tcga_brca_primary_er

# 1. Cohort (network; downloads one STAR - Counts file per primary tumor).
#    If it stops with an ERROR about failed downloads or lookups, rerun with --reuse-cache.
$PY scripts/paper/fetch_tcga_brca_er.py --out-dir $D

# 2. Main model, baselines, cross-validation, permutation test, stability
$PY scripts/paper/reproduce.py --expression $D/expression.tsv --labels $D/labels_er.tsv --output-dir paper_output

# 3. SHAP and pathway analysis of the same model
$PY scripts/paper/validation_466_explainability.py --expression $D/expression.tsv --labels $D/labels_er.tsv --explainer tree --output-dir paper_output

# 4. Federated simulation and software check (synthetic / scikit-learn data)
$PY scripts/paper/federated_sim.py --output-dir paper_output
$PY scripts/paper/external_validation.py --output-dir paper_output
```

`dataset_meta.json` records the GDC data release, the exact file query, the selection rules, counts at every step and SHA-256 hashes of the written files; `files_manifest.tsv` lists every file the query returned and why it was kept or excluded. Both are committed for the cohort used in the paper (`data/paper_datasets/tcga_brca_primary_er/`). Each `paper_run_*.json` embeds the dataset metadata, input hashes, the full protocol, package versions, the git commit and a SHA-256 of every script in this folder. `.gitattributes` keeps these scripts byte-identical on every platform, so the hashes can be checked against a fresh clone. `val_roc_auc_ensemble` in the SHAP output must equal `metrics.roc_auc` in the matching `paper_run_*.json`.

## Smoke tests

```bash
python scripts/paper/reproduce.py --minimal --output-dir paper_output
python scripts/paper/federated_sim.py --minimal --output-dir paper_output
pytest tests/test_paper_scripts_smoke.py
```

`--quick` uses fewer bootstrap, permutation and stability draws. `--n-jobs` sets the number of parallel workers for folds, permutations and subsamples (default: all cores); results do not depend on it.
