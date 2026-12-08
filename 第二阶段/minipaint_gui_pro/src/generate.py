import json
from pathlib import Path

from openai import OpenAI

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "trace" / "trace.json"
LINES_OUT = ROOT / "data" / "content" / "generated.jsonl"

# 一次最多画多少条线（模型输出长度有限）
MAX_LINES = 40

LINE_RULES = f"""输出格式（只输出这个 JSON）：
{{"task_id": "...", "lines": [{{"id": 0, "width": 2, "points": [[x, y], [x, y], ...]}}, ...]}}

规则：
- 坐标归一化到 0~1000，x 向右、y 向下
- 每条线 2~20 个点，连起来就是一笔
- 总线条数不超过 {MAX_LINES} 条
- 只画轮廓和主要的几块结构，不要试图画细节
- 不要解释，不要 markdown 代码块"""

STEP_RULES = """输出格式（只输出这个 JSON）：
{{"task_id": "...", "screen": {{"width": 810, "height": 810}}, "steps": [
  {{"step": 1, "action": "click_menu", "args": {{"menu": "file", "item": "new"}}}},
  {{"step": 2, "action": "fill_size", "args": {{"width": 810, "height": 810}}}},
  {{"step": 3, "action": "click_ok", "args": {{}}}},
  {{"step": 4, "action": "activate_tool", "args": {{"tool": "brush"}}}},
  {{"step": 5, "action": "draw_line", "args": {{"path": "data/content/generated.jsonl", "index": 0}}}},
  {{"step": 6, "action": "export_png", "args": {{"filename": "tank", "path": "output/tank.png"}}}}
]}}

规则：
- 只能用这些动作：click_menu、fill_size、click_ok、activate_tool、draw_line、export_png
- click_menu 的 menu 只能是 file；item 只能是 new、open、export
- fill_size 的宽高是 1~10000 的整数
- activate_tool 的 tool 只能是 brush、rectangle、text、fill、crop
- draw_line 的 path 必须原样写 "data/content/generated.jsonl"，index 从 0 开始，最多 {n} 条
- export_png 的 filename 只能是字母数字下划线，path 必须写 "output/<filename>.png"
- 顺序必须是：建画布（new → fill_size → click_ok）→ 选画笔 → 逐条 draw_line → export_png
- 重要：不要写 click_menu(export)，export_png 内部会自己点导出菜单，重复点会被弹窗挡住
- 不要解释，不要 markdown 代码块"""


def ask(client, prompt: str):
    r = client.chat.completions.create(
        model="deepseek-chat",
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        max_tokens=8192,
        response_format={"type": "json_object"},
    )
    c = r.choices[0].message.content.strip()
    if c.startswith("```"):
        c = c.split("\n", 1)[1] if "\n" in c else c
        c = c.rsplit("```", 1)[0]
    try:
        return json.loads(c)
    except json.JSONDecodeError:
        print("模型输出不是合法 JSON：", c[:200])
        return None


def make_lines(task: str) -> list:
    """第一次调用：只要线条坐标"""
    prompt = f"""你是绘图助手。根据任务，用折线画出形状的轮廓。

任务：{task}

{LINE_RULES}"""
    data = ask(client, prompt)
    if data is None:
        return []

    lines = data.get("lines", [])[:MAX_LINES]

    LINES_OUT.parent.mkdir(parents=True, exist_ok=True)
    with LINES_OUT.open("w", encoding="utf-8") as f:
        for i, line in enumerate(lines):
            f.write(json.dumps({"id": i,
                                "width": line.get("width", 2),
                                "points": line.get("points", [])},
                               ensure_ascii=False) + "\n")
    print(f"已写入 {len(lines)} 条线到 {LINES_OUT}")
    return lines


def make_steps(task: str, n: int) -> dict:
    """第二次调用：只要执行步骤"""
    prompt = f"""你是 GUI 操作规划器。根据任务，生成标准动作序列。

界面：miniPaint，画布 810×810，工具 brush/rectangle/text/fill/crop
线条数据：data/content/generated.jsonl，共 {n} 条，index 0~{n - 1}

任务：{task}

{STEP_RULES.format(n=n - 1)}"""
    return ask(client, prompt)


def generate(task: str):
    global client
    key = input("粘贴 DeepSeek API key：").strip()
    if not key:
        print("没有输入 key")
        return None
    client = OpenAI(api_key=key, base_url="https://api.deepseek.com")

    lines = make_lines(task)
    if not lines:
        print("没有生成线条，终止")
        return None

    data = make_steps(task, len(lines))
    if data is None:
        return None

    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=4), encoding="utf-8")
    print(f"已写入 {DATA}（{len(data.get('steps', []))} 步）")
    return data


if __name__ == "__main__":
    task = input("请输入任务：")
    generate(task)
