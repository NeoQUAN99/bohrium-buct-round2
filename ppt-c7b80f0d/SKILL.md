---
name: paper-evidence-slides
description: 从原论文 PDF 提取证据，把科学主张映射到可编辑、可渲染的学术演示与讲稿。
---

# 论文转学术 PPT

1. 从工单锁定受众、场合、时长、页数、模板、必须覆盖的章节及允许的引用。对实际 PDF 做 pdftotext -layout、逐页定位。扫描页或公式/图表需渲染看原页，必要时 OCR 后回看。每条具体结论登记页码、图/表号、方法、样本和限制。作者结论和演示解读在备注里区分。禁止从摘要/元数据代替全文结果，负面与无把握结论要留。
2. 页级安排问题、研究设计或机制、关键结果、限制与带走信息。每页一句可验证标题，页间逻辑连接，注明图、表、条件、误差和单位。优先保留原论文图表的原比例，图注与来源原页精确对应，可用原图裁切或来源明确的重绘。计算讲稿时长合计对应工单。
3. 用下述 deck.py 按现有母版与版式生成，先盘点再选择布局。可编辑文字、图表与备注作为真实对象。需要用重绘图表时，如实注明原图或可编辑程度。先用实际模板做一页验证，再批量输出。
### 模板脚本与渲染

python3 /skills/weekly-skill/deck.py <模板pptx> 先列出布局与索引。完整调用为 python3 /skills/weekly-skill/deck.py <来源pptx> <plan.json> <目标pptx>。依赖 python-pptx、Pillow。构建样例计划 {"slides":[{"master":0,"layout_index":0,"claim":"Measured trend","seconds":40,"sources":["论文 p.4 Fig.2"],"notes":"指出两条曲线的比较条件与限制。","placeholders":{"0":["Measured trend"]}}]}。实际占位符以 inventory 为准。可选 pictures 数组，每项 file、box_inches（左、上、宽、高）、alt 与指定要移除的图占位符 idx。可选 text_boxes 数组，每项 box_inches、content，可指定段落的 size_pt 与 level。使用目标布局时优先填占位符，让主题继承。编辑型输入遵守 mode=edit。其他对象按工单运行相应脚本。

已生成的目标 PPTX 用平台实际可用的办公渲染器导出 PDF 和逐页 PNG（例如 soffice --headless --convert-to pdf --outdir /app/output 目标.pptx，再 pdftoppm）。打开原生 PPTX 和实际渲染结果，核对页数、样式、换行、裁切、图表文字和讲述顺序。脚本提供母版布局与边框回读，render_verified 默认为 false，只有检查真实输出后才更新证据。发现遮挡则最少调整并重新渲染。留最终页级证据表、讲稿映射与局限。

## 运行与交付

读取 /input/case.json、实际 task.md、environment/resources.yaml 及挂载材料。以实际工单、字段字典、模板或原图为准。先将 case_id、output_contract 的必填字段/类型、文件名和证据要求写到 /app/work/checklist.md。在 /app/work 写配置和适配脚本，最终文件写入 /app/output。脚本均在 /skills/weekly-skill。使用环境已有依赖，检查实际版本与工具可用性。

交付 /app/output/result.json，逐项匹配原始 output_contract 的字段、类型和路径，包含 case_id。另附有定位的输入来源、任务特定规则及配置、实际运行证据和局限。若严格限制字段，把扩展证据放入获准的附件。结果文件写好后重新打开，确认字段、文件和报告数字相符。先保住可用部分，再处理额外要求。没有数据、尚未验证、执行失败分别报告。避免在一次成功后重复生成或覆盖有效证据。
