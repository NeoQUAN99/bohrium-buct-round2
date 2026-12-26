---
name: scientific-series-style
description: 按给定素材、阶段顺序、术语表和参考样式统一系列科研图，保留每张图的科学内容和布局，交付可复用配置、可编辑 SVG、PNG 预览与映射记录。
---

# 系列图的素材与风格统一

目标是在平台预算内（64 次调用 / 900 秒 / 16k tokens）稳定交付**风格统一的系列图（SVG + PNG）、可复用 `library.json`、`mapping.json` 及合规 `result.json`**。尽早保存可用初稿，再逐张复核完善。

## 3 步快速路径

```sh
cd /app/work
S=/skills/weekly-skill
# 第 1 步：盘点全部待处理系列图（不含仅作参考的图和素材 SVG）
python3 "$S/series.py" scan /input/inputs/series/series_*.svg > inventory.json

# 第 2 步：按真实工单编写 library.json 与 plan.json，批量构建并渲染预览
python3 "$S/series.py" build plan.json built

# 第 3 步：核查 built/*.png 后写 binding.json，交付到 /app/output（支持增量覆盖非空目录）
python3 "$S/deliver.py" /input/case.json built binding.json /app/output
```

依赖：Python 3.10+、Pillow；渲染器自动尝试 `resvg_py`、`CairoSVG`、`rsvg-convert`、`Inkscape`。

## 最小可复制模板

### 1. `library.json`（同类角色跨图只定义一次）

```json
{
  "roles": {
    "panel": { "kinds": ["rect"], "style": { "fill": "#edf8f6", "stroke": "#72b7ae", "stroke-width": 2 } },
    "caption": { "kinds": ["text"], "style": { "font-family": "Noto Sans CJK SC", "font-size": 20, "font-weight": 700, "fill": "#16394b" }, "min_font_size": 16 },
    "instrument": { "kinds": ["image", "g"], "stage": "measurement", "asset": "approved.svg" }
  }
}
```

- `asset` 相对 `library.json`，支持自包含 SVG/PNG/JPEG，建议补 `sha256` 锁定。无专用素材时省略该角色。
- 只允许统一缩字号时才加 `min_font_size`（配合整数像素 `font-size`）；若工单要求固定字号，不得自降。

### 2. `plan.json`（列出全部交付图，含新增/替换图）

```json
{
  "case_id": "REPLACE_WITH_CASE_ID",
  "library": "library.json",
  "figures": [
    {
      "source": "/input/inputs/series/series_a.svg",
      "name": "series_a",
      "counts": { "panel": 1, "caption": 1, "instrument": 1 },
      "protected": [[250, 58, 292, 82]],
      "objects": [
        { "id": "box1", "role": "panel" },
        { "id": "icon1", "role": "instrument", "stage": "measurement", "slot": [90, 10, 64, 64], "bounds": [88, 8, 156, 76] },
        { "id": "label1", "role": "caption", "old": "Measure", "bounds": [12, 82, 230, 128] }
      ]
    }
  ]
}
```

- `terms`（可选）：`{"file":"terms.csv","from":"english","to":"chinese"}`，需替换的文字加 `"term":"原文"`；如要求全量替换加 `"require_all_terms": true`。支持 UTF-8/GB18030 自动解码。
- `asset_map`（可选）：指向阶段→素材路径 JSON 字典，逐字节锁定素材哈希。
- `inventory` / `required_sources`（可选）：防止漏图或多改参考图。
- `slot` 仅用于 `<g>`，`<image>` 不写 `slot`。`bounds` 与 `protected` 用渲染像素坐标 `[左,上,右,下]`（右下不含）。
- `font_files`（可选）：在 `plan.json` 顶层按角色重新指向当前 Linux 容器已安装字体路径（可通过 `fc-list` 查询）。

### 3. `binding.json`（支持字典型、JSON Schema `properties` 型和根字段列表型 `output_contract`）

```json
{
  "files": { "series_a.svg": "series_a.svg", "series_a.png": "series_a.png", "library.json": "library.json", "mapping.json": "mapping.json" },
  "result": { "figures": ["series_a.svg", "series_a.png"], "style": "library.json", "mapping": "mapping.json" }
}
```

- 若 `library.json` 引用了 `assets/` 中的素材，`files` 需把每个相对资产路径一并列出（可在 Python 中遍历 `built/assets` 生成）。
- 若工单只要求 SVG 或 PNG，在 `binding.json` 顶层加 `"formats": ["svg"]` 或 `["png"]`。

## 关键约束与视觉复核清单

1. **只改目标，严守科学内容**：保留每张图的横竖方向、节点数量、连接箭头方向、单位、上下标与图例。不得把整张位图塞进 SVG 冒充可编辑图稿。
2. **生图/编辑模型调用**：按 `environment/resources.yaml` 实际接口调用。新增图标先生成 1 个校准样本并锁定 SHA256，跨图逐字节复用；无生图工具时诚实说明并完成可核验部分。
3. **Linux 字体与并排复核**：打开全部 `built/*.png` 并排检查同类图标轮廓/颜色/留白、中文字体有无方块（`□□□`）、标签是否裁切或互相重叠、保护区箭头是否完全未变。
4. **增补或重跑**：复用 `built/library.json` 与 `built/assets/`，对新原图 `scan` 后追加到 `plan.json` 即可；`series.py build` 与 `deliver.py` 均支持重复构建和安全覆盖输出目录。
