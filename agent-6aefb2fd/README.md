# 多步骤数据分析 Agent / Multi-Step Data Analysis Agent

**Challenge ID**: `agent-6aefb2fd` · **Skill**: `auditable-analysis-pipeline`

## 简介 / Overview
- **中文**：针对 CSV 或只读 SQLite 数据的可审计多步骤科研分析流水线，按依赖顺序串联输入检查、质控、统计分析与可视化阶段，保存每阶段 `run-log.json`、`analysis.json` 与图表证据，失败阶段显式记录且不阻断独立阶段。依赖：Python 3.10+、NumPy、SciPy、Matplotlib。
- **English**: Auditable multi-step scientific analysis pipeline for CSV and read-only SQLite inputs. Chains schema/input validation, QC, statistical inference, and plotting stages with stage-level `run-log.json`, `analysis.json`, and figure evidence, isolating failures explicitly without halting independent stages. Requirements: Python 3.10+, NumPy, SciPy, Matplotlib.

## 用法 / Usage
```sh
python3 pipeline.py <data.csv_or_sqlite> <plan.json> <new_output_dir>
```

详见 `SKILL.md` 与 `SUBMISSION.md`。 / See `SKILL.md` and `SUBMISSION.md` for full details.
