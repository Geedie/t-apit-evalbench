# T-APIT EvalBench — Benchmark Results Report

## 1. Cohort Comparison (Human Baseline vs. LLM/SLM Strategies)

| Unit | `T-APIT_abs` | `T-APIT_ent` | `OES` (Mean) | `P25` Tail | `OER` | `SCE` | `OC` / `LC` | `TTKT` | Quality Gate |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `human_baseline` | 0.9659 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.00/0.55 | 0.00 | **PASS** |
| `commercial-llm-profile::combined` | 0.9659 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.00/0.55 | 2.80 | **PASS** |
| `quantized-slm-q4-profile::combined` | 0.9659 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.00/0.55 | 2.80 | **PASS** |
| `commercial-llm-profile::chain_of_code` | 0.9041 | 0.6445 | 0.8750 | 0.8541 | 0.0000 | 0.8828 | 0.78/0.47 | 2.99 | **PASS** |
| `quantized-slm-q4-profile::chain_of_code` | 0.8938 | 0.7605 | 0.8333 | 0.8333 | 1.0000 | 1.0000 | 0.78/0.47 | 2.66 | **PASS** |
| `commercial-llm-profile::few_shot` | 0.6928 | 0.3197 | 0.2500 | 0.2500 | 1.0000 | 1.0000 | 0.56/0.35 | 0.00 | **FAIL** |
| `quantized-slm-q4-profile::few_shot` | 0.6928 | 0.3197 | 0.2500 | 0.2500 | 1.0000 | 1.0000 | 0.56/0.35 | 0.00 | **FAIL** |
| `commercial-llm-profile::zero_shot` | 0.6069 | 0.1331 | 0.0000 | 0.0000 | 1.0000 | 1.0000 | 0.44/0.31 | 0.00 | **FAIL** |
| `quantized-slm-q4-profile::zero_shot` | 0.6069 | 0.1331 | 0.0000 | 0.0000 | 1.0000 | 1.0000 | 0.44/0.31 | 0.00 | **FAIL** |

## 2. Schemathesis OpenAPI Baseline
- Schema checks on $S_0$: `19`
- Semantic `200/201` faults caught by schema fuzzing: `0/12`

## 3. Non-Parametric Statistical Analysis
- Kruskal–Wallis (OES by strategy): `H = 14.8607`, `p = 0.00194`
- Friedman (OES paired by strategy): `chi2 = 12.0`, `p = 0.007383`
- Kendall's $\tau$ (Coverage vs. `T-APIT_abs`): `tau = 0.9837`, `p = 0.000827`
- Shannon Entropy Weights: `{"D_EV": 0.0, "D_ST": 0.133077, "D_SO": 0.409316, "D_SC": 0.457608, "D_HY": 0.0}`

## 4. ISTQB® CT-AI v2.0 & CT-GenAI v1.1 Foundation Metrics
- Best AI Oracle Confusion Matrix (`commercial-llm-profile::combined`): `Precision=1.0`, `Recall=1.0`, `F1=1.0`
- Margin of Error (95% CL, $k=2$): `±0.0`
- Metamorphic Testing: `3/3` relations passed (`passed=True`)
- Estimated Benchmark Energy & Carbon Footprint: `7.0532 Wh` / `3.3502 gCO2`

## 5. Generated Figures
- [`charts/p25_tail_risk.png`](./charts/p25_tail_risk.png)
- [`charts/coverage_vs_tapit.png`](./charts/coverage_vs_tapit.png)
- [`charts/shannon_entropy_weights.png`](./charts/shannon_entropy_weights.png)
