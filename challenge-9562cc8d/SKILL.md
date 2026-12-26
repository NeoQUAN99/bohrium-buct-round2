---
name: evidence-plotting
description: 从科研 CSV 或只读 SQLite 制作投稿图、分组比较、相关热图与图注。按数据字典筛选，回读 SVG 点位，交付绘图代码、逐行依据、导出规格与可复跑结果。
---

# 科研数据可视化

在 `/app/work` 执行，先读真实工单并尽快做出第一张正确图，再补齐面板、图注、复核与 `result.json`。不得按常见数据集、示例或领域标签猜测列名、语言和输出文件名。每次尝试用新目录。

## 三步快速路径

1. **核对输入与环境**：检查 `case_id`、`task.md`、`output_contract`、数据字典、`environment/resources.yaml`。单参运行支持 `input_files` 的 bytes/sha256 核对、CSV 表头前三行与 `.sqlite`/`.db` 表列探查；双来源先核对版本、行数与键集合，勿叠加重复样本。依赖 Python 3.10+、Matplotlib 3.8+、NumPy 1.24+、Pillow 10+（`ci95` 另需 SciPy 1.10+）。无显示器用 `Agg`；中文先查 `matplotlib.font_manager` 并指定覆盖全图字符的 `font_family`（如 `Noto Sans CJK SC`），禁交方框字。

~~~sh
cd /app/work; S=/skills/weekly-skill
python3 "$S/plot_data.py" /input/case.json
python3 -c 'import matplotlib,numpy,PIL; print(matplotlib.__version__,numpy.__version__,PIL.__version__)'
~~~

2. **写 `plan.json` 并复跑核对**：CSV 默认 `utf-8-sig` 严格解析（可设 `encoding`/`delimiter`）；SQLite 用单条只读 `SELECT`/`WITH`（显式 `ORDER BY` 稳定键、`params`）。第二条命令同环境重跑并逐文件比对。

~~~sh
python3 "$S/plot_data.py" "$SRC" plan.json run1
python3 "$S/deliver.py" "$SRC" plan.json run1
~~~

3. **写 `map.json` 安全交付**：三处 `case_id` 一致，`deliver.py` 暂存回读后支持安全覆盖非空 `/app/output`，兼容根字段列表型合同与类型别名（`dict`/`list`/`float`/`bool`/`file`）；补充报告等自制附件须在 `map.json` 的 `sha256` 中给目标名与真实摘要；可在保留 `caption.md` 初稿原文的基础上追加中文/观察数值图注。

~~~sh
python3 "$S/deliver.py" "$SRC" plan.json run1 /input/case.json map.json /app/output
~~~

## 图型与核心计划字段

- **单图/多面板**：多图用 `panels` 数组浅覆盖顶层设置，`cols` 控制列数（自动标 A、B，各面板独立筛选，`n` 不相加；对比面板显式统一 `xlim`/`ylim`/`clim`/`bins`）。`why` 写选型理由，`note` 写来源与限制。未知计划键会报错。
- **支持图型（`kind`）**：
  - `scatter`：`x`/`y` 逐点绘制并检重叠数，可选 `group`（色+形）、连续色 `color`（`cividis`+`clim`）、`fit: "ols"`（按组原尺度拟合，查残差与极端点，勿推因果）。
  - `box`：`y`/`group`，显示中位数、四分位数、1.5 IQR 须及全部观测点（仅水平抖动）。
  - `hist`：`y`、`bins`（共同边界数组/正整数/`auto`），纵轴为计数；缺口边界会报错。
  - `mean` / `bar`：`y`/`group`、`error`（`sd`/`se`/`ci95`/`none`，`n=1` 不造区间，独立样本才用 t 区间）。
  - `line`：`x`/`y`（时间设 `date: true` 与统一时区 ISO，缺测断线，禁连无序类别）。
  - `corr`：`columns`（2–15 数值列），完整记录 Pearson r，固定 `[−1,1]` 并逐格带符号标注。
- **数据口径**：`id_columns` 为唯一键（同键同值留首条，冲突全隔离）；`missing` 如 `{"mass":[-999,"NA"]}`（数字按值、文本按原文，空值默认缺失，真零保留）；`bounds` 如 `{"mass":[0,null]}`（闭区间，不擅删离群）；`where` 如 `{"arm":["B","C"]}`（键核对后筛选）；`units` 与 `unit_rules` 如 `{"mass":{"column":"unit","target":"g","map":{"g":[1,0],"mg":[0.001,0]}}}`（换算后判界，未知单位隔离）；`labels`/`x_label`/`y_label`/`group_label`/`group_order`/`names`（每面板 ≤6 组）；`log_x`/`log_y`（仅正值）；`size_inches`、`dpi`（默认 300，超 6000 万像素拆图）、`font_size`（默认 9 pt，最低 7 pt）。
- **复核证据**：打开 `figure.png`/`figure.svg`/`figure.pdf`/`gray.png` 检查裁切、遮挡、灰度可辨性、图例与轴标。SVG 散点/箱图按 `gid` 回读点位（容差 `0.002 pt`）；核对 `plot-data.csv` 与 `figure-evidence.json`（`n`、`group_n`、`axes`、`marks`、`provenance`、`ledger`）；`caption.md` 仅为英文初稿，按实际观察数值补全。

## `map.json` 模板（替换为本例实际合同）

~~~json
{"case_id":"demo","result":{"figure":"chart.svg","caption":"caption.md","n":{"$plot":["panels",0,"n"]}},
 "files":{"chart.svg":"figure.svg","caption.md":"caption.md"},
 "checks":[{"field":["figure"],"artifact":"figure.svg"}]}
~~~

支持直接字段表、`properties`、基础类型、数组与 `path` 等常见合同；交付后回读 `/app/output/result.json` 并附可复跑代码（`plot_data.py`、`panels.py`、`table.py`、`plan.json`）与局限说明。

## 最小自测

~~~sh
S=/skills/weekly-skill; cd /app/work
python3 "$S/plot_data.py" "$S/example.csv" "$S/plan.json" demo
python3 "$S/deliver.py" "$S/example.csv" "$S/plan.json" demo
~~~

预期：读入 7 行，各面板保留 5 行（Control 2、Treated 3，真零保留，重复与缺失各排 1 条）；左图逐点，右图均值 ± 样本标准差。
