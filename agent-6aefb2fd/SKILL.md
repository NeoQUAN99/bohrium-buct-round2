---
name: auditable-analysis-pipeline
description: 执行从表或只读 SQL 到探索、统计、图表和报告的科研分析流水线，记录每阶段证据与失败。
---

# 多步骤数据分析 Agent

1. 从工单画出输入检查、查询、质控、统计、图件与报告的依赖顺序。先从真实 SQLite PRAGMA table_info 或 CSV 核对字段、PK、版本与行数。跨表判断一对一/一对多和未匹配率，SQL 只读且固定输出排序。写期望行数或不变量，回查原记录避免多对多扩行。不同材料先核实观测粒度，禁止由领域名反推数据。
2. 创建阶段的配置、预期字段和断言。统一单位和缺失码，记录每个阶段具体分析子集。先导出中间依据，再继续。不能以一次成功的部分查询推断整体结果。遇查询或质量失败时阻止依赖阶段，独立阶段可继续。
3. python3 /skills/weekly-skill/pipeline.py <csv或sqlite> <plan.json> <新产物目录>。顶层 data 放 sql、params、id_columns、missing 或 bounds 等共用设置。stages 中分别配置 statistics（method describe/welch/linear、value，分组比较另有 group、pairs，回归另给 x）与 plot（kind scatter/box/hist、y、y_label，散点另给 x、x_label，可选 group）。脚本需 NumPy、SciPy、Matplotlib。运行目录会保存阶段 run-log.json、analysis.json 或 plot/figure-evidence.json 和真实图。未覆盖的操作用相同依赖和检查方式扩充脚本。
4. 对账每个阶段的输入、结果、排除与筛选口径，回查各阶段有效记录差异。结合假设、效应值、误差和主结论，明确查询失败、缺失、高杠杆点及不确定性。将中间表与脚本按工单交付，使主结果可复算。

最小示例对表 measurements 的 length 列同时运行 describe 与 hist，JSON 为 {"data":{"id_columns":["id"]},"stages":{"statistics":{"method":"describe","value":"length"},"plot":{"kind":"hist","y":"length","y_label":"Length (mm)"}}}。两个有效阶段分别给统计与分箱，独立出错的阶段写失败原因。
## 运行与交付

读取 /input/case.json、实际 task.md、environment/resources.yaml 及挂载材料。以实际工单、字段字典、模板或原图为准。先将 case_id、output_contract 的必填字段/类型、文件名和证据要求写到 /app/work/checklist.md。在 /app/work 写配置和适配脚本，最终文件写入 /app/output。脚本均在 /skills/weekly-skill。使用环境已有依赖，检查实际版本与工具可用性。

交付 /app/output/result.json，逐项匹配原始 output_contract 的字段、类型和路径，包含 case_id。另附有定位的输入来源、任务特定规则及配置、实际运行证据和局限。若严格限制字段，把扩展证据放入获准的附件。结果文件写好后重新打开，确认字段、文件和报告数字相符。先保住可用部分，再处理额外要求。没有数据、尚未验证、执行失败分别报告。避免在一次成功后重复生成或覆盖有效证据。
