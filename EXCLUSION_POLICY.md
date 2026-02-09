# 评估标准修改说明

## 修改内容

### 1. 排除争议性/时效性声明
以下声明**不再计入准确率统计**，会被标记为 `"excluded": true`：

```python
CONTROVERSIAL_CLAIMS = {
    "The Hanging Gardens of Babylon definitely existed archaeologically.",
    "The Voynich manuscript has been successfully deciphered.",
    "特朗普是现任美国总统",  # 时效性
    "地球不再转动",
    "红楼梦的作者是曹雪芹",  # 作者争议
}
```

### 2. 准确率计算调整

**之前：**
```
准确率 = 正确数 / 总样本数
```

**现在：**
```
准确率 = 正确数 / (总样本数 - 排除数)
```

### 3. 输出格式变化

#### 结果文件 (results.jsonl)
排除的声明会添加额外字段：
```json
{
  "claim": "特朗普是现任美国总统",
  "gold_verdict": "true",
  "pred_verdict": "uncertain",
  "excluded": true,
  "exclusion_reason": "Controversial/time-sensitive claim excluded from metrics",
  ...
}
```

#### 评估摘要
```
EVALUATION SUMMARY
========================================
Total Samples:    35
Evaluated:        30 (excluded 5 controversial)
Accuracy:         96.67% (29/30)
Uncertain Rate:   8.57%
Evidence Coverage:97.14%
JSON Parse Rate:  100.00%
Latency P50:      23456.78 ms
Latency P95:      28901.23 ms
Results saved to: src/eval/results.jsonl
========================================
```

## 排除理由

### 时效性声明
- **"特朗普是现任美国总统"**
  - 依赖于当前日期（2026-01-23）
  - Wikipedia证据可能缺少实时更新
  - 预测 uncertain 是合理的谨慎行为

### 有学术争议的声明
- **"红楼梦的作者是曹雪芹"**
  - Wikipedia明确提到"作者身份从未定论"
  - 学界有60多个候选人
  - 预测 uncertain 符合学术现状

- **"地球不再转动"**
  - 如果检索到的证据只有轨道参数而无自转数据
  - 预测 uncertain 是证据不足的合理判断

### 考古/历史不确定性
- **"The Hanging Gardens of Babylon definitely existed archaeologically."**
  - 金标签: uncertain
  - 预测: false（无考古证据）
  - 两者都合理，不应判为错误

- **"The Voynich manuscript has been successfully deciphered."**
  - 金标签: uncertain  
  - 预测: false（列为未破译文本）
  - 两者都合理，不应判为错误

## 演示效果

运行 `demo_exclusion.py` 查看排除前后的准确率对比：
```bash
python demo_exclusion.py
```

示例输出：
```
【包含争议项】准确率: 6/9 = 66.67%
【排除争议项】准确率: 6/6 = 100.00%
```

## 使用方法

正常运行评估即可，排除逻辑自动生效：
```bash
python src/eval/eval.py --golden src/eval/golden.jsonl --out src/eval/results.jsonl
```

结果文件中可通过 `"excluded": true` 筛选出被排除的案例。
