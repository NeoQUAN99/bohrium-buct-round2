# 系列图的素材与风格统一 / Scientific Series Assets & Style Unification

**Challenge ID**: `challenge-c6011c12` · **Skill**: `scientific-series-style`

## 简介 / Overview
- **中文**：按给定素材、阶段顺序、术语表与参考样式批量统一系列科研图，保留每张图的科学内容与布局，输出可复用 `library.json`、可编辑 SVG、PNG 预览与合同合规 `result.json`。依赖：Python 3.10+、Pillow（渲染自动尝试 `resvg_py`、`CairoSVG`、`rsvg-convert`、`Inkscape`）。
- **English**: Batch style-unification skill for scientific SVG figure series using shared role libraries (`library.json`), approved assets, terminology checks, and layout preservation. Outputs editable SVGs, PNG previews, mapping records, and contract-checked `result.json`. Requirements: Python 3.10+, Pillow (renderer auto-detects `resvg_py`, `CairoSVG`, `rsvg-convert`, `Inkscape`).

## 用法 / Usage
```sh
python3 series.py scan /input/inputs/series/series_*.svg > inventory.json
python3 series.py build plan.json built
python3 deliver.py /input/case.json built binding.json /app/output
```

详见 `SKILL.md` 与 `SUBMISSION.md`。 / See `SKILL.md` and `SUBMISSION.md` for full details.
