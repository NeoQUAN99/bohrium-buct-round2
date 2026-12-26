---
name: traceclean
description: 清洗科研汇总表、转录数据和多表测量值。按工单、字典和来源核查编码、缺失码、单位、重复与质控，生成逐格审计、可复跑的清洗表及对账报告。
---

# TraceClean 2.1

先读取实际材料，再把工单落实到规则，执行、复算并按本例合同交付。`inputs.py` 自动按 UTF-8/GB18030/Latin-1 解码 CSV；`deliver.py` 先在临时目录暂存并回读校验，支持安全覆盖非空 `/app/output`，兼容字典型、JSON Schema `properties` 型和根字段列表型 `output_contract` 及常见类型别名（`dict`/`list`/`float`/`bool`/`file`），不再因工单自定义附件文件名而中断。已发表汇总值不能当作受试者或原始实验数据。不推断总体、不插补、不把未检出当零、不凭分布修复转录错误。只用 Python 3.10+ 标准库，内存内处理，输入只读。三个案例分别执行，不复用上一例的路径、单位、阈值或结论。

## 1　先界定交付与事实依据

~~~sh
cd /app/work
S=/skills/weekly-skill
python3 -V
cat /input/case.json /input/task.md
find /input -type f | sort
~~~

同时查阅实际挂载的 environment/resources.yaml、工单、数据字典、各指标单位与 QC 规则、原始表及论文。若 task.md 位于其他位置按实查找。先在工作区记录 case_id、output_contract 全树、文件名、格式、字段类型、表头顺序、粒度、分母、精度和验收限制。对照清单校验文件哈希。区分表内数据、表注、图例、均值、误差、组别、时间、重复号与单位行。逐列写下角色、规则和出处（文件、页表行列或字典字段），另存 rules_basis.md。不得假设存在隐藏故障列表或金标准。

以原始出版材料和工单为准。遇到乱码、脚注、数量级异常、疑似小数点错位，实际查原表相同组别、列头和单位；必要时看 PDF 渲染页。只修复证据唯一且允许的存储或转录错误。原文也缺失、无效或矛盾时保持待核。无法读到原文时明确依据级别。不得用质控阈值反推原数、调阈值追求更多保留行或默默删除异常。

## 2　准备本例规则并尽早试跑

在工作区写 rules.json。复制本目录模板后替换所有示例值，补入实际 case_id 和 basis。配置长表时第一参数为实际 CSV 文件。先完成主表与审计，留出时间核对证据和交付。每次用新目录。

~~~sh
python3 -B "$S/clean.py" /input/data.csv rules.json run1
python3 -B "$S/verify.py" /input/data.csv rules.json run1
~~~

- keys 填唯一标识同一测量的维度，如论文、表、组、时间、统计量、重复号。脚本自动追加指标。不能拿转录行号当真实主键。先核对键碰撞、非键列差异和独立重复。键值仅去两端空白，casefold 只列字典允许忽略大小写的键。前导零保留。dates 可设 {"time":"%Y-%m-%dT%H:%M%z"}，有时区的转 UTC，无时区不推定。需要保留首尾空白时先用可逆代理键。
- metric、value、unit 填列名。aliases 可将指标缩写映到标准指标。metrics 逐项给出 target、units、missing，可另设 basis、min、max、decimal、embedded、tolerance、iqr。数值规则推荐有限十进制字符串，单位映射 [倍率,偏移]，目标值 = 原数 × 倍率 + 偏移，倍率正，目标单位自身必须 [1,0]。µ 与 μ 等价，大小写敏感。禁用不明单位默认值。
- missing 按原文映射不同原因，先于转换。空白单列，0 默认有效。统一全角数字、全角正负号和数学负号；不同表示如 -999 和 -999.0 默认按字典逐项列出。仅在字典明确按数值等价判定时，设置指标 numeric_missing 为 true，使科学计数法等表示在单位换算前按精确数值匹配。数值相同但原因矛盾的规则会报错。支持科学计数法。decimal 可填逗号，分隔符要避开或加 CSV 引号。不猜千分位。embedded 为 true 时可从数值末尾拆出已登记单位，与单位列矛盾则隔离。单侧不等式保留方向及可换算限值，不当实测值。误差、区间、复合单元格需先按字典拆分并保留原文。
- min、max 为标准单位闭区间。对通过质控者按复合键比较组内极差，默认精确相等才留首条。仅有明确依据才给 tolerance 绝对容差，超出则全组隔离，不平均。iqr 默认关闭；只有工单允许且同一指标可比时开启。至少 4 条保留值，以排序上下半样本中位数（奇数去中位）取四分位数，围栏 1.5 IQR，超出只标记。不同量纲、人群、均值与误差不能混算。
- 同键的非测量列存在差异时，即使数值相等也标为 context_conflict，整组隔离。查 audit.json 的 context_diff。若为统计量、时间或重复号，补入 keys 重跑。仅当已确认是无关转录编号等元数据时，才可在顶层 ignore_context 数组列出这些列名。同键既有有效值又有异常行时，有效候选标 mixed_quality 供复核。
- 文本默认 UTF-8（可带 BOM），可指定 encoding、delimiter。严格解码，拒绝损坏、重复表头和错列。CSV 保持文本导入，防止表格软件截位、误转日期或执行公式。若需读 Excel、嵌套 JSON、PDF 或数据库，先用实际可用工具在工作区写可复跑的导出脚本，核对工作表、公式缓存、空格、科学计数、合并单元格、查询条件与行数，附原键与坐标。保留适配前后映射和原始哈希。

### 宽表、多表及可核对修正

配置 sources 时，命令第一参数改为数据目录，按列表顺序处理。每个文件可指定 sha256、encoding、delimiter、rename。wide 按**重命名后**的数值列逐格展开，unit 或 unit_col 二选一。按字典显式列全测量字段，未列字段作为上下文。单张长表可省略 sources。遇到同一指标跨多列的情况，在 keys 增加真实维度，并让每个 wide 条目用 dimensions 声明相同的一组新键。例如均值列填 {"metric":"C","unit":"mg/L","dimensions":{"statistic":"mean"}}，标准差列改为 sd。重复的指标与维度组合会报错，防止误并。可选 lookup 在展开前按 on 原文精确多对一连接，右表重复键报错，未匹配左行隔离，未使用的右键记入报告。以下为独立自制示意，不能照搬本例参数。

~~~json
{
  "case_id":"demo-wide","basis":"练习字典 v1 表一",
  "keys":["sample","batch"],"metric":"metric","value":"value","unit":"unit",
  "sources":[{"file":"wide.tsv","delimiter":"\t","rename":{"id":"sample"},
    "wide":{"conc":{"metric":"C","unit_col":"U"},"temp":{"metric":"T","unit":"K"}}}],
  "lookup":{"file":"index.csv","on":["sample"],"add":["batch"]},
  "corrections":[{"file":"wide.tsv","row":1,"field":"U","old":"ug/L","new":"μg/L","evidence":"练习原表第1页浓度列标题"}],
  "metrics":{
    "C":{"target":"mg/L","units":{"mg/L":[1,0],"μg/L":["0.001",0]},"missing":{"ND":"not_detected"},"min":"0"},
    "T":{"target":"°C","units":{"K":[1,"-273.15"],"°C":[1,0]}}
  }
}
~~~

corrections 为逐格有据修复，row 从表头后第 1 条数据记录起算，field 为改名前列名，old 必须精确一致，拒绝空值替换、对已识别缺失或删失值的数值替换、重复修复或找不到的坐标。程序不判断 evidence 的真实性，逐项对照原文。对单张长表 file 填文件基本名。若需不同于默认值的优先级、缺失码作用域、非线性换算、保留位数、舍入或过滤策略，写工作区适配脚本并用边界反例复测，重建受影响的表和报告，不得只改汇总数字。

## 3　核对真实产物

- clean.csv 只含合格唯一值。masked.csv 是含来源和状态的等长展开表，未保留者数值置空。ledger.csv 为全量处置台账，candidate 包含越界与冲突值，不能直接用于分析。audit.json 按 record 串联原始相关字段 original、修正后 raw、来源、规则、修复、标准值、组首编号和变更。定位使用 source.file、row、column 和 line_end。
- qc.json 的 inputs 给各原表哈希、编码、行数和字段空白率。metrics 分母为各指标原始测量单元总数（含重复），missing 含缺失码、空白与删失。counts 互斥主处置；flags 可重叠；converted 包含其后排除者。field_qc 按原文件、测量列和指标分列统计；repairs 为涉及修正的测量格数。report.md 是摘要。核对每张表的原始行数 × 映射列数、主处置之和、保留数、缺失分母、冲突组与未匹配键。逐项检查 review、absent_metrics、unused_lookup 及未识别指标。按要求另报分组分母和影响范围。
- verify.py 校验指纹、唯一键、反向单位验算、台账、置空逻辑，并从原件重跑逐文件比较。相同路径、代码和 Python 版本下复现。复跑通过仍须抽查原文，尤其是转换边界、同键不同值、疑似编码错和所有有据更正。保留运行命令、退出状态、依赖版本、源文件不可变引用与规则。不涉及随机抽样。增量数据与旧批一起重跑，按键比对新增冲突。
- 状态 review 表示需复核，非执行失败。空表、损坏、缺列、配置错误等返回非零，查看错误及失败目录 qc.json；目录不可写时读标准错误。禁止发布缺少 manifest.json 的半成品。修复后用新路径。全缺失时交付表头和逐格说明，不制造有效值。

## 4　按本次工单交付

若合同要求宽表、其他列序、指定精度、问题清单、图表或额外结构，先从审计与结果生成相应文件并独立回读逐格比对；保留源坐标。图表仅按要求做描述性展示，写清单位、分母及排除规则。把适配脚本、规则出处及所需复跑代码复制到 run1，按允许范围选择附件。不要复制无关输入或把案例数据写进 Skill。

在工作区写 plan.json。files 从交付相对路径映到 run1 中的文件。result 按真实 output_contract 填写，路径与 files 对齐，{"$qc":"kept"} 从已复算报告取数。示例仅演示接口，实际字段名和层级由 case.json 决定。顶层 rows、kept、missing、converted、duplicate_groups、conflict_groups、missing_rate 若为数值会按同名 QC 口径对照。若工单分母不同须调整核验逻辑。嵌套字段用 checks 显式绑定到报告或源文件，含点号的键可用路径数组。对额外适配附件，在 plan.json 中用 sha256 映射交付相对路径到已复核的摘要。

~~~json
{"case_id":"demo-wide","files":{"table.csv":"clean.csv","audit.json":"audit.json","qc.json":"qc.json","rules.json":"rules.json","report.md":"report.md"},
 "checks":[{"field":"n","qc":"kept"},{"field":"cleaned","artifact":"clean.csv"}],
 "result":{"cleaned":"table.csv","audit":"audit.json","quality":"qc.json","rules":"rules.json","report":"report.md","n":{"$qc":"kept"},"status":{"$qc":"status"}}}
~~~

~~~sh
python3 -B "$S/deliver.py" /input/case.json /input/data.csv rules.json run1 plan.json /app/output
~~~

使用和清洗完全相同的输入参数及空目标目录。程序复跑、核对三处 case_id，检查字段表、嵌套 properties、required、items、固定 path、路径数组和常见类型，再回读 result.json。程序核对常见类型、上下限、长度、模式和指定绑定，根层保留题面强制的 case_id。并非完整 JSON Schema 校验器，额外约束、附件语义、字段角色与单位仍须逐项对照原合同。遇到其他合同语法、已存在的输出或缺少材料时，在工作区另行适配并核对后交付。最终 /app/output/result.json 含原合同所有必填字段及 case_id；按合同保留来源、变更、未决事项与运行状态。严格字段限制下把说明置于允许的附件。材料缺失、判断不确定与运行失败分别写明，部分交付不能标成完整成功。

## 最小可运行示例

~~~sh
cd /app/work
S=/skills/weekly-skill
python3 -B "$S/clean.py" "$S/example.csv" "$S/rules.json" demo
python3 -B "$S/verify.py" "$S/example.csv" "$S/rules.json" demo
~~~

自制示例 7 格，保留 2 格（批次 01 为 1.2 mg/L，02 为 0），1 格等值重复，4 格缺失或删失。检查 audit.json 中原文 1.20、masked.csv 中的 0 与空白、qc.json 中的 review。示例只用于自测。
