"""实测演示：建十万纬布面、查样片候选、翻格/撤改前后对比候选变化。

用法（先 `docker compose up` 或 `python run.py`，再运行）：

    python scripts/demo_sample.py [base_url]

默认连 http://localhost:8000。脚本只用标准库（urllib + json）。
"""

import json
import sys
import time
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"

# 8 纬 × 4 经的小纹样，纵向重复 12500 次 => 100000 纬
PATTERN = [
    [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1],
    [1, 1, 0, 0], [0, 0, 1, 1], [1, 0, 1, 0], [0, 1, 0, 1],
]
SAMPLE = [[0, 1], ["?", 1], [1, 0]]   # 3 纬 × 2 经，第 2 纬第 1 经辨不清


def post(path, body):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def find(sample=SAMPLE, col=1, start_row=0, limit=20):
    t0 = time.perf_counter()
    data = post("/api/sample/find", {
        "sample": sample, "col": col, "start_row": start_row, "limit": limit,
    })
    ms = (time.perf_counter() - t0) * 1000
    return data, ms


def main():
    fab = post("/api/fabric", {
        "pattern": PATTERN, "rep_h": 12500, "rep_w": 2, "max_float": 3,
    })["fabric"]
    print(f"布面：{fab['height']} 纬 × {fab['width']} 经，纹样 "
          f"{fab['ph']}×{fab['pw']}，改格 {len(fab['edits'])} 个")

    before, ms = find()
    rows = [c["row"] for c in before["candidates"][:3]]
    print(f"翻格前：候选总数={before['total']}，最小 3 个纬号={rows}，"
          f"耗时 {ms:.2f} ms")
    picked = before["candidates"][0]["row"]

    flip = post("/api/cell/flip", {"r": picked, "c": 1})["action"]
    after, ms = find()
    rows2 = [c["row"] for c in after["candidates"][:3]]
    print(f"翻转 ({flip['r']}, {flip['c']}) {flip['from']}→{flip['to']} 后："
          f"候选总数={after['total']}，最小 3 个纬号={rows2}，耗时 {ms:.2f} ms")
    verify = post("/api/sample/verify",
                  {"sample": SAMPLE, "row": picked, "col": 1})
    print(f"已选位置 ({picked}, 1) 核对：matches={verify['matches']}，"
          f"失配={verify['mismatches']}")

    post("/api/cell/revert", {"r": picked, "c": 1})
    restored, ms = find()
    ok = post("/api/sample/verify",
              {"sample": SAMPLE, "row": picked, "col": 1})["matches"]
    print(f"撤销后：候选总数={restored['total']}，最小 3 个纬号="
          f"{[c['row'] for c in restored['candidates'][:3]]}，"
          f"耗时 {ms:.2f} ms，已选位置 matches={ok}")


if __name__ == "__main__":
    main()
