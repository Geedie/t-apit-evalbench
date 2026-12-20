# T-APIT EvalBench — Benchmark Results Report

## 1. Cohort Comparison (Human Baseline vs. LLM/SLM Strategies)

| Unit | `T-APIT_abs` | `T-APIT_ent` | `OES` (Mean) | `P25` Tail | `OER` | `SCE` | `OC` / `LC` | `TTKT` | Quality Gate |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `human_baseline` | 0.9645 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.00/0.53 | 0.00 | **PASS** |
| `commercial-llm-profile::combined` | 0.9645 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.00/0.53 | 2.79 | **PASS** |
| `quantized-slm-q4-profile::combined` | 0.9543 | 0.9790 | 0.9833 | 1.0000 | 0.6000 | 0.9571 | 0.96/0.51 | 2.79 | **PASS** |
| `commercial-llm-profile::chain_of_code` | 0.8970 | 0.8780 | 0.8500 | 0.8333 | 0.6000 | 0.9531 | 0.78/0.46 | 2.76 | **PASS** |
| `quantized-slm-q4-profile::chain_of_code` | 0.8929 | 0.8739 | 0.8333 | 0.8333 | 1.0000 | 1.0000 | 0.78/0.46 | 2.63 | **PASS** |
| `commercial-llm-profile::few_shot` | 0.6363 | 0.3822 | 0.1750 | 0.0625 | 0.4000 | 0.7982 | 0.47/0.31 | 0.00 | **FAIL** |
| `commercial-llm-profile::zero_shot` | 0.6073 | 0.4545 | 0.0000 | 0.0000 | 1.0000 | 1.0000 | 0.44/0.32 | 0.00 | **FAIL** |
| `quantized-slm-q4-profile::few_shot` | 0.5684 | 0.2921 | 0.1625 | 0.0625 | 0.3000 | 0.7073 | 0.42/0.28 | 0.00 | **FAIL** |
| `quantized-slm-q4-profile::zero_shot` | 0.4499 | 0.1267 | 0.0000 | 0.0000 | 0.4000 | 0.7422 | 0.27/0.20 | 0.00 | **FAIL** |

## 2. Schemathesis OpenAPI Baseline
- Schema checks on $S_0$: `20`
- Semantic `200/201` faults caught by schema fuzzing: `0/12`

## 3. Non-Parametric Statistical Analysis
- Kruskal–Wallis (OES by strategy): `H = 37.5801`, `p = 0.0`
- Friedman (OES paired by strategy): `chi2 = 29.7273`, `p = 2e-06`
- Kendall's $\tau$ (Coverage vs. `T-APIT_abs`): `tau = 0.9856`, `p = 0.000315`
- Shannon Entropy Weights: `{"D_EV": 0.126712, "D_ST": 0.136604, "D_SO": 0.377704, "D_SC": 0.232301, "D_HY": 0.126679}`

## 4. ISTQB® CT-AI v2.0 & CT-GenAI v1.1 Foundation Metrics
- Best AI Oracle Confusion Matrix (`commercial-llm-profile::combined`): `Precision=1.0`, `Recall=1.0`, `F1=1.0`
- Margin of Error (95% CL, $k=5$): `±0.0`
- Metamorphic Testing: `3/3` relations passed (`passed=True`)
- Estimated Benchmark Energy & Carbon Footprint: `17.822 Wh` / `8.4654 gCO2`

## 5. Generated Figures
- [`charts/p25_tail_risk.png`](./charts/p25_tail_risk.png)
- [`charts/coverage_vs_tapit.png`](./charts/coverage_vs_tapit.png)
- [`charts/shannon_entropy_weights.png`](./charts/shannon_entropy_weights.png)
