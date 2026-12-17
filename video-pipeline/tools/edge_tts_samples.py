#!/usr/bin/env python3
import asyncio, os

SENT = "\u4e0b\u7740\u5927\u96e8\uff0c\u5979\u5374\u7b11\u4e86\u3002\u56e0\u4e3a\u5979\u521a\u6536\u5230\u4e86\u5f55\u53d6\u901a\u77e5\u4e66\u3002"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice-samples")
VOICES = [
    ("xiaoxiao", "zh-CN-XiaoxiaoNeural"),
    ("xiaoyi",   "zh-CN-XiaoyiNeural"),
    ("yunxi",    "zh-CN-YunxiNeural"),
    ("yunyang",  "zh-CN-YunyangNeural"),
    ("yunjian",  "zh-CN-YunjianNeural"),
]

async def one(name, voice):
    import edge_tts
    mp3 = os.path.join(OUT, name + ".mp3")
    await edge_tts.Communicate(SENT, voice).save(mp3)
    print("OK", name, voice, os.path.getsize(mp3), flush=True)

async def main():
    os.makedirs(OUT, exist_ok=True)
    for name, voice in VOICES:
        try:
            await one(name, voice)
        except Exception as e:
            print("FAIL", name, voice, repr(e)[:120], flush=True)
    print("SAMPLES_DONE", OUT, flush=True)

asyncio.run(main())
