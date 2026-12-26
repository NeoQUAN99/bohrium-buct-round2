---
name: evidence-statistics
description: 按数据字典和研究设计分析 CSV 或只读 SQLite 科研记录，核对样本、分组与单位，计算描述统计、推断检验、效应量、区间与多重校正，交付图表、审计与可复跑解读。
---

# 统计分析与结果解读

在 `/app/work` 执行，输入只读，无网络依赖。需 Python 3.10+、NumPy 1.23+、SciPy 1.11+。缺包或失败时如实报告，不编造检验；`partial` 查原因，`review` 查提示。

## 三步快速路径

1. **查工单与结构**：读 `/input/case.json`、`task.md`、`environment/resources.yaml` 与数据，记 `case_id`、`output_contract`、类型、路径、单位、精度与设计；查重复键与连接基数（禁多对多扩行）。

~~~sh
cd /app/work; S=/skills/weekly-skill
find /input -type f | sort
python3 -c "import sqlite3,numpy,scipy; print(sqlite3.sqlite_version,numpy.__version__,scipy.__version__)"
python3 -B "$S/analyze.py" --schema /input/data.sqlite
~~~

2. **写 `plan.json` 并复核**：一个计划对应一个主要结局与分析集（不同任务用不同输出基名）。CSV 默认 `utf-8-sig` 严格解析（可设 `encoding`/`delimiter`）；SQLite 仅允许只读 `SELECT`/`WITH`（`sql`、`params`）。

~~~sh
D=/input/data.sqlite
python3 -B "$S/analyze.py" "$D" plan.json analysis.json
python3 -B "$S/chart.py" analysis.json
python3 -B "$S/deliver.py" "$D" plan.json analysis.json
~~~

3. **写 `mapping.json` 安全交付**：`deliver.py` 从原件重跑并核对 `case_id`、样本量、状态、合同与哈希，暂存回读后支持安全覆盖非空 `/app/output`，兼容根字段列表型合同与类型别名（`dict`/`list`/`float`/`bool`/`file`）；原 `analysis.json`/`analysis.svg` 勿手改，可在保留 `analysis.md` 自动原文基础上追加领域解读。

~~~sh
python3 -B "$S/deliver.py" "$D" plan.json analysis.json /input/case.json mapping.json /app/output
~~~

## 关键约束与方法速查

- **数据集**：Concrete 区分龄期与强度单位，查非线性与共线性，非因果；Iris 确认 `bezdekIris` 防萼片花瓣互换；Wine 类别按分类处理，核对首列与特征顺序。均以当前工单为准。
- **键、缺失与单位**：`id_columns` 用真实观测键（同键相同留首条，冲突整组隔离；未指定则告警）。`missing` 按列填数组（数字码按数值等价，字符串去空白统一负号，保留前导零，0 有效）；`bounds` 闭区间；`unit_rules` 设 `column`/`target`/`map`（目标 `[1,0]`）。`provenance.flow` 按排除前组别记排除数与比例，`unassigned_n` 单列。`1.5 IQR` 仅标记不删。
- **方法（`method`）**：
  - `describe`：可选 `group`，给 `n`、均值与 t 区间、标准差、分位数、偏度、Shapiro–Wilk 与 Levene。
  - `welch`：Welch F、分数 df、η²；两两比较（`pairs` 左减右）给 t、均值差、区间、d、Hedges g 与 Holm（含缺组）；`leave_one_out_range` 仅敏感性；可选 `threshold`。
  - `anova`：经典 F、η²、Tukey 区间及 Welch+Holm 对照。
  - `rank`：Kruskal–Wallis、两两 Mann–Whitney、Holm、秩二列相关及重采样区间（999 次，`seed` 默认 2026）。
  - `paired`：宽表前测 `x`、后测 `value`（单位一致），给配对 t、差值诊断、区间与 `dz`。
  - `linear`：`x` 为列名或数组，OLS 给斜率、t 区间、HC3 SE 与近似区间、F、R²、调整 R²、排除截距 `p_holm`、VIF、Cook、Koenker 与留一极值。
  - `correlation`：Pearson r、Fisher z 区间、Holm 与 Spearman。
  - 扩展：`welch`/`anova`/`paired` 支持 `effect_bootstrap`（200–20000）与 `seed`。多结局同族写 `family.json`（预设 `primary`: `holm`/`bh`），跑 `python3 -B "$S/family.py" "$D" family.json adjusted.json`。不显著≠等效。

## 模板示意（替换为本例实际值）

`plan.json`：

~~~json
{"case_id":"demo","method":"welch","value":"score","group":"arm",
 "id_columns":["subject"],"sql":"SELECT subject, arm, score FROM observations WHERE visit=? ORDER BY subject",
 "params":[1],"units":{"score":"mg/L"},"missing":{"score":["NA","-999"]},
 "expected_groups":["A","B","C"],"confidence":0.95,"basis":"字典表一，比较三组均值。"}
~~~

`mapping.json`（`$stat` 路径数组防手抄，`checks` 支持 `digits`，附加文件写 `sha256`）：

~~~json
{"case_id":"demo","files":{"stats.json":"analysis.json","summary.md":"analysis.md","plot.svg":"analysis.svg","plan.json":"plan.json"},
 "checks":[{"field":["n"],"stat":["provenance","analysis_n"]},{"field":["stats"],"artifact":"analysis.json"}],
 "result":{"stats":"stats.json","summary":"summary.md","plot":"plot.svg","n":{"$stat":["provenance","analysis_n"]},"status":{"$stat":["status"]}}}
~~~

## 最小自测

~~~sh
S=/skills/weekly-skill; cd /app/work
python3 -B "$S/analyze.py" "$S/example.csv" "$S/plan.json" example.json
python3 -B "$S/chart.py" example.json
python3 -B "$S/deliver.py" "$S/example.csv" "$S/plan.json" example.json
~~~

预期：读入 7 行排 1 缺失；A/B 各 3 行，A−B = −3 mg/L，df = 4，p ≈ 0.02131（小样本提示）。
