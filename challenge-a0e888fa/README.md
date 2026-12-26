# 科研数据清洗与处理 / Scientific Data Cleaning & Processing

**Challenge ID**: `challenge-a0e888fa` · **Skill**: `traceclean`

## 简介 / Overview
- **中文**：基于 Python 3.10+ 标准库的科研表格清洗与审计工具（输入只读、内存处理）。支持编码自动识别、缺失码与单位换算、重复与上下文冲突隔离、逐格溯源（`audit.json`）、掩码表（`masked.csv`）、台账（`ledger.csv`）、质控报告（`qc.json` / `report.md`）与合同交付校验。
- **English**: Stdlib-only (Python 3.10+) scientific table cleaning and auditing skill (read-only inputs, in-memory processing). Covers CSV decoding, missing-value codes, unit conversion, duplicate and context-conflict quarantine, cell-level audit trails (`audit.json`), masked outputs (`masked.csv`), full ledger (`ledger.csv`), QC reporting (`qc.json` / `report.md`), and contract-validated delivery.

## 用法 / Usage
```sh
python3 -B clean.py <data.csv_or_dir> rules.json run1
python3 -B verify.py <data.csv_or_dir> rules.json run1
python3 -B deliver.py /input/case.json <data.csv_or_dir> rules.json run1 plan.json /app/output
```

### 最小示例 / Minimal Example
```sh
python3 -B clean.py example.csv rules.json demo
python3 -B verify.py example.csv rules.json demo
```

详见 `SKILL.md` 与 `SUBMISSION.md`。 / See `SKILL.md` and `SUBMISSION.md` for full details.
