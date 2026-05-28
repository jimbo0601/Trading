"""测试投研 API - 把 YOUR_TOKEN 换成你的 token 然后运行"""
import requests
import json

TOKEN = "ta-sk-dR8Wl8IZF5u5QAkcQ1xQzY8oejx7XwepAicd_JLPAutByqo-MTAIqqKngxwqXA8Uv7OfxvDUwgDbcfo9ACauXg"
BASE = "http://localhost:5173"

# 1. 提交分析任务
print("=== 提交分析任务 ===")
resp = requests.post(
    f"{BASE}/v1/analyze",
    headers={"Authorization": f"Bearer {TOKEN}"},
    json={
        "symbol": "600519.SH",
        "query": "分析贵州茅台短线机会",
        "dry_run": True  # dry_run = True 会同步返回结果，不用等
    }
)
print(f"状态码: {resp.status_code}")
data = resp.json()
print(json.dumps(data, ensure_ascii=False, indent=2)[:500])
