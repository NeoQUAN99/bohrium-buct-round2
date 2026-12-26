# 科研数据可视化 / Scientific Data Visualization

**Challenge ID**: `challenge-9562cc8d` · **Skill**: `evidence-plotting`

## 简介 / Overview
- **中文**：从科研 CSV 或只读 SQLite 生成投稿级图表（散点、箱线、直方图、均值误差棒、折线、相关热图及多面板拼图），回读 SVG 点位与统计口径，保留绘图代码、逐行依据、导出规格与可复跑验证。依赖：Python 3.10+、Matplotlib 3.8+、NumPy 1.24+、Pillow 10+（`ci95` 另需 SciPy 1.10+）。
- **English**: Publication-grade scientific visualization skill for CSV and read-only SQLite data. Produces scatter, box, histogram, mean/error-bar, line, correlation heatmap, and multi-panel figures with SVG point readback, explicit unit/missing-value handling, reproducible scripts, and verified delivery. Requirements: Python 3.10+, Matplotlib 3.8+, NumPy 1.24+, Pillow 10+ (SciPy 1.10+ for `ci95`).

## 用法 / Usage
```sh
python3 -B plot_data.py /input/case.json
python3 -B plot_data.py <data.csv_or_sqlite> plan.json figure_out
python3 -B deliver.py <data.csv_or_sqlite> plan.json figure_out /input/case.json mapping.json /app/output
```

详见 `SKILL.md` 与 `SUBMISSION.md`。 / See `SKILL.md` and `SUBMISSION.md` for full details.
