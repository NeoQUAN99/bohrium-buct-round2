# 统计分析与结果解读 / Statistical Analysis & Result Interpretation

**Challenge ID**: `challenge-c0e1e220` · **Skill**: `evidence-statistics`

## 简介 / Overview
- **中文**：按数据字典与研究设计对 CSV 或只读 SQLite 科研记录执行描述统计、假设检验（`describe` / `welch` / `anova` / `rank` / `paired` / `linear` / `correlation`）、效应量、置信区间与多重比较校正（`family.py`：Holm / BH），生成图表、审计台账并重跑复核后交付。依赖：Python 3.10+、NumPy 1.23+、SciPy 1.11+。
- **English**: Reproducible statistical analysis skill for CSV and read-only SQLite research records. Supports `describe`, `welch`, `anova`, `rank`, `paired`, `linear` (with HC3 robust SE and diagnostics), `correlation`, bootstrap effect-size CIs, and cross-endpoint multiplicity correction (`family.py`: Holm / BH), with full provenance and replay verification before delivery. Requirements: Python 3.10+, NumPy 1.23+, SciPy 1.11+.

## 用法 / Usage
```sh
python3 -B analyze.py --schema /input/data.sqlite
python3 -B analyze.py <data.csv_or_sqlite> plan.json analysis.json
python3 -B chart.py analysis.json
python3 -B deliver.py <data.csv_or_sqlite> plan.json analysis.json
python3 -B deliver.py <data.csv_or_sqlite> plan.json analysis.json /input/case.json mapping.json /app/output
```

### 最小示例 / Minimal Example
```sh
python3 -B analyze.py example.csv plan.json example.json
python3 -B chart.py example.json
python3 -B deliver.py example.csv plan.json example.json
```

详见 `SKILL.md` 与 `SUBMISSION.md`。 / See `SKILL.md` and `SUBMISSION.md` for full details.
