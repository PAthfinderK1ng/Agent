# Wiki Fact-Checking Agent（通用主题）

一个 **Wikipedia 证据驱动的事实核查 Agent**：  
使用 MediaWiki Action API 抓取证据 → 使用 DeepSeek 基于证据给出 verdict → 服务化 + 可评测。

---

## 一、项目目标

- 输入任意 **claim（一句话断言）**
- 自动检索 Wikipedia 作为 **唯一证据来源**
- 基于证据判断 claim 的真实性
- **不允许编造**，证据不足直接返回 `uncertain`
- 输出结构化 JSON，适合集成到系统或评测

---

## 二、输入 / 输出定义

### 输入
```json
{
  "claim": "The Moon is Earth's only natural satellite."
}
```

### 输出（严格 JSON）
```json
{
  "verdict": "true | false | uncertain",
  "evidence": [
    {
      "page": "Moon",
      "quote": "The Moon is Earth's only natural satellite.",
      "url": "https://en.wikipedia.org/wiki/Moon"
    }
  ],
  "notes": "",
  "confidence": 0.92
}
```

---

## 三、硬约束（必须遵守）

1. **只能基于 Wikipedia evidence 判断**
2. 禁止常识补全 / 推理外推
3. quote 必须逐字来自 evidence 原文
4. 证据不足、口径不一致 → verdict = `uncertain`
5. 无论任何错误，接口都必须返回合法 JSON

---

## 四、系统架构

```
claim
  ↓
Wikipedia Search API
  ↓
候选页面（top N）
  ↓
Extracts（intro 纯文本）
  ↓
段落切分 + 相关性筛选（topK）
  ↓
DeepSeek（严格 prompt）
  ↓
verdict + evidence（JSON）
```

---

## 五、Wikipedia API 使用

### 1️⃣ 搜索页面（list=search）
```http
GET https://en.wikipedia.org/w/api.php
  ?action=query
  &format=json
  &list=search
  &srsearch=Albert Einstein
  &srlimit=5
```

### 2️⃣ 拉取页面摘要（prop=extracts）
```http
GET https://en.wikipedia.org/w/api.php
  ?action=query
  &format=json
  &prop=extracts
  &titles=Albert_Einstein
  &explaintext=1
  &exintro=1
  &redirects=1
```

---

## 六、项目结构

```
wiki-factcheck-agent/
├── README.md
├── requirements.txt
├── logs/
└── src/
    ├── service/
    │   ├── app.py
    │   └── schemas.py
    ├── wiki/
    │   ├── client.py
    │   └── evidence.py
    ├── llm/
    │   ├── deepseek_client.py
    │   └── prompts.py
    ├── core/
    │   └── checker.py
    └── eval/
        ├── golden.jsonl
        └── eval.py
```

---

## 七、核心模块说明

### `wiki/client.py`
- Wikipedia 搜索（search）
- Wikipedia 摘要抓取（extracts）

### `wiki/evidence.py`
- 段落切分
- 简单关键词相关性筛选（MVP）

### `core/checker.py`
- 主链路：claim → evidence → verdict
- 兜底逻辑（无证据 / JSON 失败 → uncertain）

### `llm/deepseek_client.py`
- OpenAI 兼容接口
- DeepSeek Chat / Reasoner

---

## 八、DeepSeek Prompt 设计原则

System Prompt：
- 你是事实核查助手
- 只能使用提供的 evidence
- evidence 不足 → uncertain
- 必须输出严格 JSON
- quote 必须逐字来自 evidence

---

## 九、评测（Evaluation）

### golden.jsonl 示例
```json
{"id":"g001","claim":"The Moon is Earth's only natural satellite.","label":"true"}
{"id":"g002","claim":"Marie Curie discovered penicillin.","label":"false"}
{"id":"g003","claim":"The largest city depends on the definition used.","label":"uncertain"}
```

### 评测指标
- Accuracy（三分类）
- Uncertain rate
- Evidence coverage
- JSON parse rate
- Quote validity
- 延迟（p50 / p95）

---

## 十、运行方式

### 安装依赖
```bash
pip install -r requirements.txt
```

### 启动服务
```bash
uvicorn src.service.app:app --reload
```

### 调用接口
```bash
curl -X POST http://127.0.0.1:8000/check \
  -H "Content-Type: application/json" \
  -d '{"claim":"The Moon is Earth\'s only natural satellite."}'
```

### 跑评测
```bash
python src/eval/eval.py
```

---

## 十一、MVP 三天计划

### Day 1
- FastAPI + schemas
- /check mock
- trace 日志

### Day 2
- Wikipedia search + extracts
- 段落切分 + topK

### Day 3
- DeepSeek 接入
- golden.jsonl（≥50 条）
- eval.py 出统计结果

---

## 十二、后续可扩展方向

- BM25 / TF-IDF 段落检索
- 多页面证据融合
- quote 服务端强校验
- Wikipedia 多语言支持
- Evidence / Search 缓存

---

**This project is designed to be simple, auditable, and evaluation-friendly.**