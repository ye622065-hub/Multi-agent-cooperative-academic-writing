# 排版模板（用户模板）

内置模板：通用 / 理工 / 法学 / 经管。  
用户模板：把 `*.json` 放进本目录即可，无需改代码；启动后或在导出时会自动识别（按文件名或 `name` 字段）。

## 最小示例

```json
{
  "name": "某校学报",
  "description": "自然科学版投稿格式",
  "title_font": "黑体",
  "body_font": "宋体",
  "size": 10.5,
  "line": 1.5,
  "indent": 2
}
```

字段说明（与 `app/exporter.py` 使用的字段对应）：

| 字段 | 含义 |
|---|---|
| `name` | 模板名，前端下拉与 `school_template` 里填的就是它 |
| `description` | 说明文字（前端候选里显示） |
| `title_font` | 标题字体（中文） |
| `body_font` | 正文字体（中文） |
| `size` | 正文字号（磅） |
| `line` | 行距（倍数） |
| `indent` | 首行缩进（字符数） |

其余字段会原样保留，可供后续投稿自检 / 期刊导出按字段读取（阈值、图表要求等）。

## 接口

- `GET /api/templates` — 内置 + 用户模板列表
- `POST /api/templates` — 保存（写 `data/templates/<name>.json`）
- `DELETE /api/templates/{name}` — 删除用户模板

内置模板不能覆盖或删除。
