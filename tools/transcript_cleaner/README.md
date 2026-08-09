# transcript_cleaner — 访谈转写稿清洗流水线

Cleans interview transcripts exported as .docx by ASR tools (腾讯会议 "文字记录"
style). Kept free of any interview content on purpose — per-file correction
configs and outputs live outside this public repo.

对腾讯会议式的录音转写 docx 做三件事：

1. **去事件标识**：删除头部「文字记录 / 会议主题 / 上传时间 / 智能纪要」元信息块，
   以及每句前的 `说话人 N 00:00:00` 时间戳；
2. **说话人分角**：把 `说话人 1/2/3…` 按配置映射为 `访问员 / 受访患者 / 受访家属` 等
   角色（转写系统偶尔会把同一个人拆成多个 ID，配置里把它们映射到同一角色即可）；
3. **词汇纠错**：按配置逐条做精确字符串替换（药品商品名/分子名、医院名等优先），
   每条纠错都带 `expect` 出现次数断言——次数对不上会直接报错，防止静默漏改/误改。

## 用法

```bash
# 1) docx -> 清洗后的 JSON（结构化，保留时间戳字段便于溯源）
python3 clean_transcript.py 原始转写.docx config.json cleaned.json

# 2) JSON -> 成品 docx（需要 npm 包 docx：npm install docx）
node build_docx.js cleaned.json 纠正版.docx
```

## config.json 示例（内容为虚构示意）

```json
{
  "title": "访谈记录　录音 000（2026年1月1日）",
  "note": "说话人：访问员、受访患者",
  "speakers": {"1": "访问员", "2": "受访患者", "3": "受访患者"},
  "corrections": [
    {"find": "阿司匹林（错例）", "replace": "阿司匹林", "expect": 1,
     "why": "示例：药名规范"}
  ]
}
```

注意：

- `corrections` 是**有序**的精确替换，先长串后短串，避免相互覆盖；
- 转写正文与说话人标记既可能各占一段，也可能在同一段内以软换行分隔，
  两种版式都能解析；
- 逐字稿风格的口头重复、语气词建议保留，只纠"错词"，不改"说法"。
