# 论文转学术 PPT / Paper to Academic Slides

**Challenge ID**: `ppt-c7b80f0d` · **Skill**: `paper-evidence-slides`

## 简介 / Overview
- **中文**：从原论文 PDF 提取逐页证据，将科学主张映射到基于真实模板母版与占位符的可编辑学术 PPT 与讲稿备注，支持版式盘点、证据页码定位与渲染后核查。依赖：`python-pptx`、Pillow（以及平台可用的 LibreOffice/`pdftoppm` 渲染器）。
- **English**: Skill for converting research paper PDFs into editable, evidence-grounded academic slide decks and speaker notes. Inventories real master layouts and placeholders via `deck.py`, maps claims and figures to source pages, and supports post-render visual inspection. Requirements: Python 3.10+, `python-pptx`, Pillow (plus LibreOffice/`pdftoppm` when available).

## 用法 / Usage
```sh
# 盘点模板版式与占位符 / Inventory master layouts and placeholders
python3 deck.py <template.pptx>

# 按计划生成目标 PPTX / Build target PPTX from plan JSON
python3 deck.py <source.pptx> <plan.json> <output.pptx>
```

详见 `SKILL.md` 与 `SUBMISSION.md`。 / See `SKILL.md` and `SUBMISSION.md` for full details.
