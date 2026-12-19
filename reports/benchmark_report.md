# T-APIT EvalBench — Benchmark Results Report

## 1. Cohort Comparison (Human Baseline vs. LLM/SLM Strategies)

| Unit | `T-APIT_abs` | `T-APIT_ent` | `OES` (Mean) | `P25` Tail | `OER` | `SCE` | `OC` / `LC` | `TTKT` | Quality Gate |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `human_baseline` | 0.9662 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.00/0.55 | 0.00 | **PASS** |
| `commercial-llm-profile::combined` | 0.9662 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.00/0.55 | 2.79 | **PASS** |
| `quantized-slm-q4-profile::combined` | 0.9559 | 0.9661 | 0.9833 | 1.0000 | 0.6000 | 0.9571 | 0.96/0.53 | 2.79 | **PASS** |
| `commercial-llm-profile::chain_of_code` | 0.8981 | 0.8694 | 0.8500 | 0.8333 | 0.6000 | 0.9531 | 0.78/0.48 | 2.76 | **PASS** |
| `quantized-slm-q4-profile::chain_of_code` | 0.8940 | 0.8806 | 0.8333 | 0.8333 | 1.0000 | 1.0000 | 0.78/0.48 | 2.63 | **PASS** |
| `commercial-llm-profile::few_shot` | 0.6362 | 0.3081 | 0.1750 | 0.0625 | 0.4000 | 0.7982 | 0.47/0.31 | 0.00 | **FAIL** |
| `commercial-llm-profile::zero_shot` | 0.6072 | 0.4831 | 0.0000 | 0.0000 | 1.0000 | 1.0000 | 0.44/0.32 | 0.00 | **FAIL** |
| `quantized-slm-q4-profile::few_shot` | 0.5921 | 0.2258 | 0.1625 | 0.0625 | 0.3000 | 0.7073 | 0.42/0.27 | 0.00 | **FAIL** |
| `quantized-slm-q4-profile::zero_shot` | 0.4972 | 0.1623 | 0.0000 | 0.0000 | 0.4000 | 0.7422 | 0.27/0.19 | 0.00 | **FAIL** |

## 2. Schemathesis OpenAPI Baseline (Full 12/12 Faults)
- Schema checks on $S_0$: `19`
- Semantic `200/201` faults caught by schema fuzzing: `0/12`

## 3. Non-Parametric Statistical Analysis
- Kruskal–Wallis (OES by strategy): `H = 37.5801`, `p = 0.0`
- Friedman (OES paired by strategy): `chi2 = 29.7273`, `p = 2e-06`
- Kendall's $\tau$ (Coverage vs. `T-APIT_abs`): `tau = 0.9856`, `p = 0.000315`
- Shannon Entropy Weights: `{"D_EV": 0.120115, "D_ST": 0.181564, "D_SO": 0.358039, "D_SC": 0.220199, "D_HY": 0.120084}`

## 4. ISTQB® CT-AI v2.0 & CT-GenAI v1.1 Foundation Metrics
- Best AI Oracle Confusion Matrix (`commercial-llm-profile::combined`): `Precision=1.0`, `Recall=1.0`, `F1=1.0`
- Margin of Error (95% CL, $k=5$): `±0.0`
- Metamorphic Testing (`Order` & `Inventory` SUT): `3/3` relations passed (`passed=True`)
- Estimated Benchmark Energy & Carbon Footprint: `17.822 Wh` / `8.4654 gCO2`

## 5. Generated Figures
- [`charts/p25_tail_risk.png`](./charts/p25_tail_risk.png)
- [`charts/coverage_vs_tapit.png`](./charts/coverage_vs_tapit.png)
- [`charts/shannon_entropy_weights.png`](./charts/shannon_entropy_weights.png)
