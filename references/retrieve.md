## 复现快照检索

从实际需求拆出必要概念、同义词和明确筛选项，区分主题词与排除条件。读取组织方允许的响应文件。支持 Crossref、Europe PMC 的常见 JSON 记录和整理出的 JSON 数组，每个来源文件路径相对于配置。其他格式先在工作目录转换，保留原记录 ID、文件名和字段映射。下方仅示范参数结构。

~~~json
{"sources":["snapshot.json"],"concepts":[["library","文献库"],["indexing","索引"]],"min_groups":2,"exclude":["editorial"],"years":[2010,2026],"known_ids":[]}
~~~

~~~sh
python3 /skills/weekly-skill/scripts/retrieve.py search.json view
~~~

view/matches.json 保留所有记录。count 指原始候选条数。标题、主题词、摘要的字面命中分别使用 3、1.5、1 的相对权重，稀有概念优先。每组只取最高权重，按原序稳定破同分。命中缺口和排除词只标记待核，回看原文核实词义、否定和缺失元数据。相同 DOI 或题名的冲突列表供人工核定，增量状态用上次 ID 或 DOI 直接比对。检索得分只是初排，不作为质量证据。

按题目规定的最终数量和字段另行生成结果集、证据与排除记录。缺少独立相关性标注时不虚报 Precision 或 nDCG。保留每轮真实检索式、查询范围、失败状态和变化原因。
