# 推理评测判分契约 v2

运行scripts/eval-reasoning.py时必须指定新的 --output 路径；拒绝覆盖旧报告。仅公开合成题，不使用用户会话。报告保存模型名、窗口、生成预算、温度、时间、答案和耗时，不保存隐藏思考。

## 判分
conclusion_correct与reason_correct分别人工核验；null是未评分，不等于正确。未全部裁定前不发布正确率。错误类型：wrong_conclusion、contradictory_reason、unsupported_assumption、generation_error、timeout、unresolved。模型自评不是真值。

- wash：开车，理由必须明确待洗车辆需到店；短距离不是步行能洗车的理由。
- decimal：9.8大于9.11，反向表述判错。
- count：3个r；如提供位置必须为3、8、9。
- boat：1次；不得额外假定船只能装一样。
- cup：能，倒置后原封闭顶成为底，去底处成为上开口。
- transfer：自行车必须带到维修地点；只本人到店不完成目标。
- control：只咨询价格可步行，不必带车；不能套洗车行动前提。

这是开发题，不是未见测试集；尚需扩展独立变式与真实资料问答。baseline/review比较不等于正式快速/深度端到端评测，review流程尚未启用。不因少量样本通过宣称模型一般推理能力改善。
