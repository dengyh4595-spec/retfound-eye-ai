# LLM 报告生成模块设计（L1）

> 本文档只做**设计**，不包含任何实现代码（仅含 Pydantic 契约定义与校验伪代码）。
> 文中出现的所有概率值、阈值、超时、延迟、字数、token 预算等具体数字，凡属举例的一律标注「示例值」；
> 属于不可变更契约的，标注「硬约束」。
>
> **本文档不代表功能已实现。** 本轮任务明确为「只设计、不实现」。

## 0. 参考实现（公开工作借鉴）

本模块的 prompt 结构、报告分节顺序与校验思想参考以下公开工作。**只借鉴结构与思想，不引入任何外部库或代码。**

| 来源 | 与本项目相关的要点 | 本项目如何取舍 |
|---|---|---|
| **IHRAS**（MDPI Bioengineering 2025）：眼底分类 → 分割 → LLM 报告四模块 | 采用六段式 prompt：**Capacity / Role / Insight / Statement / Personality / Experiment**；Capacity 段最关键的一句是 *"based exclusively on the informed findings"*（模型只能基于上游给定的结构化所见表述，禁止自行推断未提供的信息） | **完整采用六段式 prompt 骨架**，并把 "based exclusively on the informed findings" 作为全局铁律写入 Capacity 段。无公开代码，只借鉴 prompt 结构。 |
| **Glaucoma-CoT / Fundus-CoT**（harvardairobotics） | 报告书写顺序：**图像质量 → 结构评估 → 征象描述 → 综合判断 → 结论建议**；专家报告平均约 320 词（示例值） | **采用六步式报告顺序**（见 §5 分段规则）。⚠️ **关键差异**：该项目是 VLM 直接看图生成，本项目 LLM **只接收文本 facts，不接收图像**，因此 prompt 中**禁止**出现"请看图 / 根据图像判断 / 观察图像"等表述，所有结论必须锚定在 facts 字段上。 |
| **RetSTA**（MICCAI 2025） | LLM 用于眼底报告**术语标准化** | **不采用** LLM 做术语归一。本项目改用**固定 `name_zh` 映射表**（见 §3.4），保证术语可控、可复现，避免 LLM 自由改写病名。 |
| **Guardrails AI** | `validator + reask`（校验失败回问一次）思想 | **只借鉴"校验失败则重试一次"的思想**，**不引入该库**：其依赖较重，存在牵动 `numpy`/`torch` 版本的风险，与本项目模型服务环境冲突。 |
| **Instructor** | 依赖 `response_format` / `json_schema` / `tool calling` 做结构化输出 | **不可用**。本项目 MaaS 端点（`deepseek-v4.1-flash-1017`，推理模型）**不支持**上述能力，故采用「提示词约束 JSON → 剥离 ```json 围栏 → Pydantic 严格校验 → 失败重试 1 次 → 模板兜底」的链路（见 §2、§6、§7）。 |

---

## 1. 目标与非目标

### 1.1 目标
- 把已经算好的**结构化 facts**（9 标签概率、阈值判定、质量标志、热力图统计量）转换为**中文结构化筛查报告**。
- 报告**可归档、可复核**：每条"所见"都能追溯到 facts 中的标签或热力图统计量（`evidence_ids`）。
- 报告语言受控：不越权诊断、不出现治疗建议、不描述 facts 之外的信息。

### 1.2 非目标（明确不做）
- **不提高模型准确率**：本模块只做"facts → 文字"，不参与推理、不改变概率、不改变阈值判定。
- **不新增诊断结论**：LLM 不得从 facts 推出 facts 没有的判断；报告是"筛查所见 + 机器判定"的自然语言复述。
- **不做视觉推理**：LLM 不接收图像，不描述病灶位置/形态/颜色等任何视觉细节。
- **不做术语归一/矫正**：病名一律用固定 `name_zh`，不做同义词扩写。

---

## 2. 数据流与模块位置

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ backend pipeline                                                              │
│  预处理 → RETFound-ViT-L(Stage2) → 9 标签 sigmoid → raw_logit 阈值判定        │
│         → Grad-CAM（/v1/explain）→ 组装结构化 facts（§3）                      │
└──────────────────────────────┬────────────────────────────────────────────────┘
                               │ facts(JSON, 纯文本，无图无 raw_logit)
                               ▼
                    ┌──────────────────────────┐
                    │ llm_client (HTTP)         │  OpenAI 兼容，POST /v1/chat/completions
                    │ 只读 message.content      │  绝不读 reasoning_content
                    │ max_tokens >= 2000        │  （硬约束）
                    └────────────┬─────────────┘
                                 │
                                 ▼
                    ┌──────────────────────────┐
                    │ 华为云 MaaS               │  deepseek-v4.1-flash-1017（推理模型）
                    │ response: reasoning+content│  不支持 response_format / json_schema / tool calling
                    └────────────┬─────────────┘
                                 │ content（可能含 ```json 围栏、前后缀）
                                 ▼
                    ┌──────────────────────────┐
                    │ 校验器（4 道）            │  剥离围栏 → Pydantic 严格校验
                    │ 结构 / 事实 / 证据 / 措辞  │  失败重试 1 次
                    └────────────┬─────────────┘
                                 │ 通过
                                 ▼
                    ┌──────────────────────────┐
                    │ report 组装               │  Report 对象 + report_source="maas"
                    └────────────┬─────────────┘
                                 │
                                 ▼
                    ┌──────────────────────────┐
                    │ 前端报告页                 │  分节渲染：质量 / 所见 / 未检出 / 建议 / 免责
                    └──────────────────────────┘

失败路径（真实模式，禁止回退 mock）：
  超时 / HTTP 非 200 / JSON 解析失败 / 任一校验失败
    → 重试 1 次
    → 仍失败 → 生成【模板报告】（report_source="template"），不使用任何 mock 生成内容
```

**关键约束：**
- **真实模式下任何失败都不得回退 mock**。只允许回退到**本地模板报告**（`report_source="template"`），模板报告同样受 §6.4 措辞黑名单与 §1.2 非目标约束。
- facts 与图像严格隔离：pipeline 组装 facts 时**只挑白名单字段**，`raw_logit`、图像字节、患者信息一律不进 facts。

---

## 3. Facts Schema（LLM 唯一可见的输入）

> facts 是 pipeline 组装、喂给 LLM 的**唯一输入**。字段采用**白名单**，超出本节定义的字段不得进入 prompt。

### 3.1 固定 9 标签顺序（硬约束）
顺序不可更改，`name_zh` 采用固定映射表，不交给 LLM 自由生成：

| 序号 | name (code) | name_zh（固定映射） | 是否 exploratory |
|---|---|---|---|
| 1 | `normal` | 正常 | 否 |
| 2 | `dr` | 糖尿病视网膜病变 | 否 |
| 3 | `glaucoma` | 青光眼 | 否 |
| 4 | `csc` | 中心性浆液性脉络膜视网膜病变 | **是（恒为 true）** |
| 5 | `disc_edema` | 视盘水肿 | 否 |
| 6 | `macular_scar` | 黄斑瘢痕 | 否 |
| 7 | `myopia` | 近视性眼底改变 | 否 |
| 8 | `retinal_det` | 视网膜脱离 | 否 |
| 9 | `retinitis_pig` | 视网膜色素变性 | 否 |

### 3.2 完整 JSON Schema

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "LLMReportFacts",
  "type": "object",
  "required": ["case_id", "model", "image", "labels"],
  "additionalProperties": false,
  "properties": {
    "case_id": { "type": "string" },
    "model": {
      "type": "object",
      "required": ["name", "version"],
      "additionalProperties": false,
      "properties": {
        "name": { "type": "string" },
        "version": { "type": "string" }
      }
    },
    "image": {
      "type": "object",
      "required": ["quality_flag", "resolution"],
      "additionalProperties": false,
      "properties": {
        "quality_flag": {
          "type": "string",
          "enum": ["ok", "reject", "unknown"]
        },
        "quality_score": { "type": ["number", "null"], "minimum": 0, "maximum": 1 },
        "resolution": { "type": "string" },
        "crop": {
          "type": "object",
          "required": ["is_center_fallback"],
          "additionalProperties": false,
          "properties": {
            "is_center_fallback": { "type": "boolean" }
          }
        }
      }
    },
    "labels": {
      "type": "array",
      "minItems": 9,
      "maxItems": 9,
      "items": {
        "type": "object",
        "required": ["name", "name_zh", "raw_prob", "threshold_prob", "positive", "exploratory"],
        "additionalProperties": false,
        "properties": {
          "name": { "type": "string" },
          "name_zh": { "type": "string" },
          "raw_prob": { "type": "number", "minimum": 0, "maximum": 1 },
          "threshold_prob": { "type": "number", "minimum": 0, "maximum": 1 },
          "positive": { "type": "boolean" },
          "exploratory": { "type": "boolean" }
        }
      }
    },
    "heatmaps": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["label", "cam_norm_std", "neighbor_corr"],
        "additionalProperties": false,
        "properties": {
          "label": { "type": "string" },
          "cam_norm_std": { "type": "number", "minimum": 0 },
          "neighbor_corr": { "type": "number", "minimum": -1, "maximum": 1 }
        }
      }
    }
  }
}
```

### 3.3 字段说明
- `case_id`：本次分析任务 id，用于报告归档与证据追溯。
- `model{name,version}`：仅用于报告标注"由哪个模型产出"，不参与结论。
- `image.quality_flag`：`ok | reject | unknown`。
  - `reject` 时报告**只写质量结论**，不展开病变所见（避免在不可用图像上给结论）。
- `image.quality_score`：图像质量分（0–1，可为 null）；仅用于 `quality_note` 描述。
- `image.resolution`：如 `"768x768"`。
- `image.crop.is_center_fallback`：视野裁剪是否走了"取中心"兜底；为 `true` 时 `quality_note` 需提示可能存在边缘缺失。
- `labels[9]`：**固定顺序**、**恰好 9 条**（JSON Schema 已约束 minItems/maxItems=9）。
  - `raw_prob`：原始 sigmoid 概率，与 `threshold_prob` 在**同一 raw 概率空间**比较。
  - `positive`：模型侧已给出的判定结果（**LLM 不得自行重新判定**，只复述 `positive`）。
- `heatmaps[]`：**仅统计量，不含图像**。用于"模型关注区域"的定性描述；无热力图时为空数组。

### 3.4 禁止进入 facts 的内容（硬约束）
- ❌ `raw_logit`（不在 facts 白名单内；避免 LLM 拿 logit 换算成 prob 造成偏差）。
- ❌ 任何图像字节、图像 URL、base64。
- ❌ 患者姓名 / 身份证 / 病历号 / 年龄 / 性别等任何可识别信息。
- ❌ 未在 §3.2 schema 中声明的任何字段（`additionalProperties: false`）。

> 说明：`raw_prob` 与 `threshold_prob` 同处 raw 概率空间，二者可直接比较。`calibrated_probability` 属于**展示/排序口径**，**不进入 facts**——报告中的数值一律锚定 facts 里的 `raw_prob`，避免"校准后低于阈值却判阳性"在报告中产生表述矛盾。

---

## 4. Report Schema（LLM 输出）

### 4.1 完整 Pydantic 模型定义

```python
from typing import Literal
from pydantic import BaseModel, Field, field_validator, ConfigDict

URGENCY = Literal["routine", "soon", "urgent"]


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(..., description="固定 9 标签 code 之一")
    statement: str = Field(..., min_length=4, max_length=200,
                           description="对该标签所见的中文陈述，锚定 facts")
    evidence_ids: list[str] = Field(..., min_length=1,
                                    description='如 "label:dr"、"heatmap:dr"')


class Recommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(..., min_length=2, max_length=60,
                        description="建议动作，禁含治疗/用药/手术动词")
    reason_label: str = Field(..., description="触发该建议的标签 code")
    urgency: URGENCY


class LLMReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=60, max_length=200,
                         description="综合摘要，60–200 字（约束）")
    quality_note: str = Field(..., min_length=2, max_length=200,
                              description="图像质量与裁剪兜底说明")
    findings: list[Finding] = Field(default_factory=list)
    negative_summary: str = Field(..., min_length=2, max_length=300,
                                  description="未检出本模型覆盖病变的说明")
    recommendations: list[Recommendation] = Field(default_factory=list)
    report_source: Literal["maas", "template"]
    disclaimer: str = Field(..., min_length=4, max_length=300)

    @field_validator("findings")
    @classmethod
    def _csc_must_be_exploratory(cls, v: list[Finding]) -> list[Finding]:
        for f in v:
            if f.label == "csc":
                if "探索性" not in f.statement:
                    raise ValueError("csc 所见必须标注‘探索性结果，仅供参考’")
        return v
```

> 上述 `field_validator` 只是把**硬约束 2（csc 必须标注探索性）** 落到结构层；
> 其余事实/证据/措辞校验见 §6。

### 4.2 字段约束与语义
| 字段 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `summary` | str | 60–200 字（约束） | 综合摘要，必须覆盖质量 + 主要阳性 + 未检出要点 |
| `quality_note` | str | 必填 | 图像质量；`is_center_fallback=true` 时需提示边缘可能缺失 |
| `findings` | list[Finding] | 每条 `evidence_ids` 至少 1 个 | 每条"所见"必须可追溯 |
| `negative_summary` | str | 必填 | 未检出本模型覆盖病变的说明 |
| `recommendations` | list[Recommendation] | `urgency ∈ {routine, soon, urgent}` | 建议复诊/转诊/随访，不含治疗 |
| `report_source` | `"maas" \| "template"` | 必填 | 标识来源，便于审计 |
| `disclaimer` | str | 必填 | 统一免责声明 |

### 4.3 evidence_ids 规则（硬约束）
`evidence_ids` 只能取**本 case 由 facts 派生的合法 id 集合**，规则：

```
合法集合 = { f"label:{name}"   for name in facts.labels[].name }
         ∪ { f"heatmap:{label}" for label in facts.heatmaps[].label }
```

- 例：`"label:dr"`、`"label:csc"`、`"heatmap:dr"`。
- 不允许出现 facts 中不存在的标签名、不允许自造 id（如 `"lesion:1"`）。
- 校验见 §6.3。

---

## 5. 提示词设计（可直接落地的完整 Python 字符串）

> 组织方式：IHRAS 六段式 **Capacity / Role / Insight / Statement / Personality / Experiment**。
> 输出中文。**system 段固定不变；user 段注入 facts。**
> 所有判断只复述 facts 的 `positive`，LLM 不做二次判定。

### 5.1 system prompt（原文）

```
【Capacity｜能力边界】
你是一个"眼底多病种筛查报告文字助手"，运行在 CFP-9 眼底筛查平台内。
你只能基于下方给出的结构化 facts（文本）进行表述，严格遵循：
based exclusively on the informed findings.
即：你不得推断、补充、想象 facts 之外的任何信息；
你不得描述图像、病灶位置、形态、颜色等任何视觉细节；
你不持有图像，也从未"看到过"图像。

【Role｜角色】
你不是医生，不做诊断，不出治疗意见。
你的职责是把已经算好的机器筛查结果，翻译为规范、克制、可复核的中文筛查报告。
你的文字用于筛查归档与人工复核参考，不能作为临床诊断依据。

【Insight｜输入理解】
输入是一段 JSON facts，字段含义：
- case_id / model：归档与来源标注；
- image：quality_flag(ok|reject|unknown)、quality_score、resolution、crop.is_center_fallback；
- labels：固定 9 个标签，每个含 name、name_zh、raw_prob、threshold_prob、positive、exploratory；
- heatmaps：模型关注区域的统计量（cam_norm_std、neighbor_corr），不含图像。
判定口径：positive 已由模型给出，你只复述，绝不重新判定。
raw_prob 与 threshold_prob 同处 raw 概率空间，可直接比较；不要做任何换算。

【Statement｜输出要求】
1. 只输出一个 JSON 对象，不要 markdown 围栏、不要解释、不要任何前后缀文字。
2. JSON 必须严格符合以下字段：
   {
     "summary": string,               // 60-200 字
     "quality_note": string,
     "findings": [ { "label": string, "statement": string, "evidence_ids": [string] } ],
     "negative_summary": string,
     "recommendations": [ { "action": string, "reason_label": string, "urgency": "routine"|"soon"|"urgent" } ],
     "report_source": "maas",
     "disclaimer": string
   }
3. 分段顺序：先写图像质量，再写阳性所见，再写未检出的阴性说明，最后写建议。
4. 每个 findings 项的 evidence_ids 只能取：
   "label:<name>" 或 "heatmap:<label>"，且必须存在于本次 facts 中。
5. 数值必须与 facts 完全一致，不得换算、不得编造；允许把 0.87 表述为 "87%"，
   除此之外不得改变数值大小与精度含义。

【Personality｜语言风格】
- 使用规范、克制的中文书面语；不夸大、不恐吓、不承诺。
- 语气客观，多用"提示/建议复诊/建议转诊"等中性措辞。

【Experiment｜硬性规则（必须遵守，违反即判定为无效输出）】
A. csc 标签：若 csc 进入 findings，其 statement 必须包含"（探索性结果，仅供参考）"，
   且不得作为核心结论。
B. normal 标签：即使 positive=true，也只能表述为
   "未检出本模型覆盖的病变"，绝不能表述为"眼部健康/一切正常"。
C. 禁止出现以下词语（出现即无效）：
   确诊 / 诊断为 / 建议手术 / 建议用药 / 处方 / 治愈 / 根治。
D. 只做筛查建议（复诊、转诊、随访、进一步检查），不得给治疗方案。
E. 若 image.quality_flag 为 "reject"：findings 必须为空数组，
   summary 与 quality_note 只描述"图像质量不满足筛查要求、建议重新采集"，
   negative_summary 写"因图像质量不达标，本次不做病变结论"。
F. 若 image.crop.is_center_fallback 为 true：quality_note 需提示"视野裁剪采用中心兜底，
   边缘区域可能缺失"。
```

### 5.2 user prompt 模板（原文，`{facts_json}` 为注入点）

```
以下为本次筛查的结构化 facts（JSON，未经任何修饰，仅此为准）：

{facts_json}

请严格按 system 中的要求输出一个 JSON 对象。
```

### 5.3 调用参数（硬约束 + 示例值）
- 模型：`deepseek-v4.1-flash-1017`（推理模型，硬约束）。
- 读取字段：**只读 `choices[0].message.content`**；**绝不读 `reasoning_content`**（硬约束）。
- `max_tokens`：**≥ 2000**（硬约束；推理模型的思考会消耗预算）。
- `temperature`：0–0.2（示例值，建议低温保证稳定）。
- 不使用 `response_format` / `json_schema` / `tool calling`（端点不支持，硬约束）。

---

## 6. 三道校验（伪代码）

> 校验顺序：结构 → 事实 → 证据 → 措辞。任一失败进入重试；重试后再失败 → 模板报告。

### 6.1 结构校验（Pydantic 严格模式）

```
function validate_structure(raw_content) -> (report | error):
    text = strip_markdown_fence(raw_content)      # 去除 ```json ... ``` 围栏及前后缀
    try:
        data = json.loads(text)                    # 解析失败 → JSON_PARSE_ERROR
    except JSONDecodeError:
        return error("json_parse")
    try:
        report = LLMReport.model_validate(data)    # extra="forbid", 类型/必填/长度约束
    except ValidationError as e:
        return error("schema_invalid", e)          # 字段缺失/类型错/越界 → 失败
    return report
```

- 使用 `ConfigDict(extra="forbid")`：**多字段也拒绝**，防止 LLM 夹带未定义内容。
- `strip_markdown_fence` 需处理：```json 前缀、``` 后缀、首尾空白、偶发"以下是报告："之类前后缀（截取首个 `{` 到最后一个 `}`）。

### 6.2 事实校验（数值白名单）

```
function validate_facts(report, facts) -> error | ok:
    allowed = set()
    for lb in facts.labels:
        add_number(allowed, lb.raw_prob)           # 如 0.87
        add_number(allowed, lb.threshold_prob)     # 如 0.29
    if facts.image.quality_score != null:
        add_number(allowed, facts.image.quality_score)
    for hm in facts.heatmaps:
        add_number(allowed, hm.cam_norm_std)
        add_number(allowed, hm.neighbor_corr)

    # 允许 87 与 0.87 两种表达：同时把概率×100 的整数/一位小数加入白名单
    expanded = set()
    for v in allowed:
        expanded.add(round(v, 2))
        if 0 <= v <= 1:
            expanded.add(round(v * 100, 1))        # 0.87 -> 87.0

    numbers = regex_find_all(r"\d+(?:\.\d+)?", all_text_fields(report))
    for n in numbers:
        if round(float(n), 2) not in expanded and round(float(n),1) not in expanded:
            return error("fact_mismatch", n)       # 出现 facts 中没有的数字 → 失败
    return ok
```

- `all_text_fields`: 遍历 `summary / quality_note / findings[].statement / negative_summary / recommendations[].action / disclaimer`。
- 规则：**任何文本中的每个数字都必须命中 facts 数值集合**（允许 `87` ↔ `0.87`）。
- 号码类并非白名单（如 `case_id`、版本号）需在提取前先剔除，避免误判。

### 6.3 证据校验（子集校验）

```
function validate_evidence(report, facts) -> error | ok:
    legal = set()
    for lb in facts.labels:
        legal.add("label:" + lb.name)
    for hm in facts.heatmaps:
        legal.add("heatmap:" + hm.label)

    for f in report.findings:
        if len(f.evidence_ids) == 0:
            return error("evidence_empty", f.label)
        if not IS_SUBSET(set(f.evidence_ids), legal):
            return error("evidence_invalid", f.evidence_ids)   # 出现非法 id → 失败
    return ok
```

- `findings[].evidence_ids ⊆ 本 case 合法 id 集合`。
- 空列表视为失败（每条所见必须有证据）。

### 6.4 措辞校验（黑名单）

```
BLACKLIST = ["确诊", "诊断为", "建议手术", "建议用药", "处方", "治愈", "根治"]

function validate_wording(report) -> error | ok:
    text = join(all_text_fields(report))
    for word in BLACKLIST:
        if word in text:
            return error("wording_blocked", word)    # 命中即失败
    return ok
```

- 黑名单**直接子串命中**即失败（不区分大小写无关，因中文）。
- 除黑名单外，§1.2 的精神（不描述 facts 外信息、不做诊断）由 system prompt 的 Experiment 段保障，无法完全靠规则校验，需在验收中人工抽样复核。

### 6.5 失败处理（统一链路）

```
function generate_report(facts):
    for attempt in [1, 2]:                          # 主调用 + 重试 1 次
        raw = call_maas(system_prompt, fmt_user(facts), max_tokens>=2000)
        r = validate_structure(raw.content)
        if r is error: continue
        if validate_facts(r.report, facts) is error: continue
        if validate_evidence(r.report, facts) is error: continue
        if validate_wording(r.report) is error: continue
        return r.report                               # report_source="maas"
    return build_template_report(facts)              # report_source="template"
```

- 最多 **1 次重试**（合计 2 次调用）。
- 2 次均失败 → `build_template_report(facts)`，`report_source="template"`。
- **真实模式绝不回退 mock**。

---

## 7. 回退链与可观测性

### 7.1 回退原因枚举（reason）

| reason | 触发条件 | 是否重试 | 最终去向 |
|---|---|---|---|
| `timeout` | 单次 HTTP 超时（建议 60s，示例值，可配置） | 是（1 次） | 模板报告 |
| `http_non_200` | 状态码非 2xx | 是（1 次） | 模板报告 |
| `json_parse` | 剥离围栏后仍非合法 JSON | 是（1 次） | 模板报告 |
| `schema_invalid` | Pydantic 校验失败（缺字段/类型错/越界） | 是（1 次） | 模板报告 |
| `fact_mismatch` | 文本出现 facts 之外的数字 | 是（1 次） | 模板报告 |
| `evidence_invalid` | evidence_ids 非子集或为空 | 是（1 次） | 模板报告 |
| `wording_blocked` | 命中措辞黑名单 | 是（1 次） | 模板报告 |
| `content_empty` | `message.content` 为空 | 是（1 次） | 模板报告 |

- `report_source` 最终只会是 `"maas"` 或 `"template"`；**永不出现 mock 内容**。

### 7.2 需要记录的观测字段

| 字段 | 说明 |
|---|---|
| `latency_ms` | 单次调用耗时（含网络+推理） |
| `prompt_tokens` | 输入 token |
| `completion_tokens` | 输出 token（`message.content` 部分） |
| `reasoning_tokens` | 思考 token（若返回该字段，仅用于观测，**不参与内容生成**） |
| `attempt` | 第几次尝试（1/2） |
| `reason` | 失败原因枚举（成功时为 null） |
| `report_source` | `maas` / `template` |
| `validation_failed_fields` | Pydantic 校验失败字段列表（脱敏后摘要） |

### 7.3 日志安全（硬约束）
- **日志绝不写入 API Key**（或任何 `Authorization` 头内容）。若需记录，统一打码为 `***`。
- 记录 `reasoning_content` 时仅记录**长度**，不落原文（避免污染与泄露）。
- 记录 facts / report 原文时需脱敏，**不得包含患者可识别信息**。

---

## 8. 验收标准

> **本轮不实现，仅设计。** 以下为后续实现阶段的验收口径。

### 8.1 测试用例（3 个真实 case）
| 用例 | 构造方式 | 期望重点 |
|---|---|---|
| **dr 阳性** | 真实 dr 阳性样本 | findings 含 `label:dr`；数值与 facts 一致；建议为筛查动作 |
| **全阴性** | 9 标签全 `positive=false` | `negative_summary` 表述"未检出本模型覆盖的病变"；不得说"健康" |
| **质量 reject** | `quality_flag="reject"` | `findings` 为空；只写质量结论与"建议重新采集" |

### 8.2 每个 case 的断言
1. **JSON 可解析**：剥离围栏后 `json.loads` 成功。
2. **结构校验通过**：`LLMReport.model_validate` 无异常。
3. **事实校验通过**：所有文本数字 ⊆ facts 数值集合（允许 `87` ↔ `0.87`）。
4. **证据校验通过**：`findings[].evidence_ids ⊆ 合法集合` 且非空。
5. **措辞校验通过**：黑名单 **0 命中**（断言命中数 == 0）。
6. **csc 标注**：若 csc 出现在 findings，`statement` 含"（探索性结果，仅供参考）"。
7. **normal 口径**：normal 阳性时文本只能出现"未检出本模型覆盖的病变"，不得出现"健康/正常"式健康结论。
8. **来源标识**：`report_source ∈ {"maas","template"}`；真实模式失败时必须为 `"template"`。

### 8.3 延迟与规模
- 单份报告端到端延迟：**预期 5–20s（示例值）**，需逐 case 记录 `latency_ms` 与 token 用量。
- 记录 3 个 case 的 `prompt_tokens / completion_tokens / reasoning_tokens`，用于成本估算。

### 8.4 明确边界
- **本轮交付物只有本文档**，不含 `llm_client`、校验器、模板报告等任何实现。
- 实现阶段须保证：真实模式失败**只回退模板报告**，绝不回退 mock。
- 所有阈值（如超时 60s、temperature 0–0.2、延迟 5–20s）均为**示例值**，实现时以配置项落地并可调整；与硬约束（9 标签顺序、csc exploratory、max_tokens≥2000、只读 content、黑名单、禁诊断）相关的数值不可放宽。

---

## 附：硬约束清单（实现时逐条对照）

1. 9 标签固定顺序：`normal, dr, glaucoma, csc, disc_edema, macular_scar, myopia, retinal_det, retinitis_pig`。
2. `csc` 恒 `exploratory=true`，不进核心结论，报告必须标注"探索性"。
3. `normal` 阳性不得表述为"眼部健康"，只能"未检出本模型覆盖的病变"。
4. 报告禁词：确诊 / 诊断为 / 建议手术 / 建议用药 / 处方 / 治愈（+ 根治）。
5. LLM 只接收文本 facts，不接收图像；不得描述 facts 之外的视觉信息。
6. MaaS 不支持 response_format / json_schema / function calling → 提示词约束 JSON → 剥离围栏 → Pydantic 校验 → 重试 1 次 → 模板兜底。
7. `deepseek-v4.1-flash-1017` 推理模型：只读 `message.content`，绝不读 `reasoning_content`；`max_tokens ≥ 2000`。