# Aim 2 Step 1：本地复跑

本目录是**公开参考样例**，不是模型输出或封存测试集。姓名、邮箱、人物和活动均为自制素材。

## 做了什么

- `backend/app/rule_contract.py`：纯 Python 标准库校验，保留非空原文行、规则/问题/逐段对账，计算快照摘要。
- `scripts/check-rule-contract.py`：命令行入口，无参数跑四组参考草稿、四类反例和语义错误控制；`--input` 校验自定义 `{source,draft}`。
- `backend/tests/test_rule_contract.py`：定向测试类型、引用、版本摘要、例外关系、JSON 入口和 CLI。

## 为什么这样做

结构合法、原文引用存在、人确认、实际执行是四件不同的事。此步只做前两件中的**结构一致性**，不判断规则是否忠实于原文，不确认也不执行。所有例外仍是草稿关系，不能据此直接驱动第一阶段。

## 怎么验证

在仓库根目录执行（不必启动 Ollama 或工作台）：

```bash
python3 scripts/check-rule-contract.py
cd backend
.venv/bin/python -m pytest tests/test_rule_contract.py -q
```

预期：四条 `reference_examples` 的 `contract_valid=true`；四条 `negative_checks` 的 `rejected=true`；`changed_source_changes_hash=true`。

`semantic_error_control` 故意把学生改成所有人，仍然 `contract_valid=true`、`semantic_review=not_performed`、`confirmed=false`、`executed=false`。这不是漏修，而是证明结构校验不能代替语义评审。

自定义输入是单个 JSON 对象（不是 `cases.json` 的数组）：

```bash
python3 scripts/check-rule-contract.py --input /path/to/input.json
```

格式有效退出 0；输入错误退出 2，返回 `code/path/message`，不回显输入正文。超限不截断：原文 4000 字符、规则/问题各20条，JSON256 KiB；拒绝重复JSON字段、NaN、非法引用。没有新增产品 API 或页面。

## 结果为什么可靠

- 本批定向测试45项通过，后端全量217项通过；全量仍有既有Starlette/httpx弃用警告，不是本模块报错。
- 参考样例摘要与云文档的独立复刻示例一致，CLI在仓库外目录也已测试。
- 自动校验不会修改参考样例、调用模型或写业务数据库；脚本输出保留未评审、未确认和未执行状态。
- 条件误解、背景错误归类、冲突漏报或待支持说明遗漏仍需独立人工语义核验。本步没有模型准确率或产品全链路结论。

下一步先由开发者核对这些参考规则，并准备独立验收输入，再进入 Step 2 本机模型提取基线。
