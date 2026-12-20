"""Speed test for StudyBuddy AI (Groq).

Times each mode (Summary, Flashcards, Quiz) three times with the same prompts
and settings as app.py. Run it from the project folder:

    python speed_test.py
"""
import json
import os
import statistics
import time

from dotenv import load_dotenv
from groq import Groq

load_dotenv(override=True)
MODEL = os.getenv("MODEL", "openai/gpt-oss-120b")
KEY = os.getenv("GROQ_API_KEY", "")
RUNS = 3

SYSTEM = (
    "You are a helpful university tutor. Use ONLY the notes provided by the "
    "student. If the notes are too thin, say less rather than inventing facts. "
    "Respond with valid JSON only: no markdown, no commentary."
)
PROMPTS = {
    "Summary": 'Return JSON: {"title": string, "bullets": [5-7 short key points], '
               '"keyTerms": [{"term": string, "def": string}] (max 5)}',
    "Flashcards": 'Return JSON: {"cards": [{"q": string, "a": string}]} with 8 flashcards.',
    "Quiz": 'Return JSON: {"questions": [{"q": string, "options": [4 strings], '
            '"answer": index 0-3, "why": string}]} with 5 multiple-choice questions.',
}
SAMPLE = (
    "Photosynthesis is the process by which plants, algae and some bacteria convert "
    "light energy into chemical energy. It takes place in chloroplasts, which contain "
    "chlorophyll. In the light-dependent reactions, light splits water, releasing oxygen "
    "and producing ATP and NADPH. In the Calvin cycle, which happens in the stroma, the "
    "plant uses ATP and NADPH to fix carbon dioxide into glucose. The overall equation "
    "is 6CO2 + 6H2O + light -> C6H12O6 + 6O2."
)


def run(client, mode):
    t0 = time.perf_counter()
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": f"{PROMPTS[mode]}\n\nNOTES:\n{SAMPLE}"}],
        response_format={"type": "json_object"},
        max_completion_tokens=3000,
        temperature=0.3,
        **({"reasoning_effort": "low"} if MODEL.startswith("openai/gpt-oss") else {}),
    )
    secs = time.perf_counter() - t0
    try:
        json.loads(resp.choices[0].message.content)
        ok = True
    except Exception:
        ok = False
    return secs, ok, resp.usage.completion_tokens


def main():
    if not KEY:
        print("GROQ_API_KEY is missing from .env")
        return
    print(f"Model: {MODEL}   ({RUNS} runs per mode)\n")
    client = Groq(api_key=KEY, max_retries=3, timeout=60)
    medians = []
    for mode in PROMPTS:
        times, valid, tokens = [], 0, 0
        for _ in range(RUNS):
            try:
                secs, ok, out = run(client, mode)
                times.append(secs)
                valid += ok
                tokens = out
            except Exception as e:
                print(f"  {mode:<11} FAILED: {e}")
        if times:
            med = statistics.median(times)
            medians.append(med)
            print(f"  {mode:<11} median {med:5.2f} s   (min {min(times):.2f}, max {max(times):.2f})   "
                  f"valid JSON {valid}/{len(times)}   output tokens ~{tokens}")
    if medians:
        print(f"\n  Typical full round (one of each mode): {sum(medians):.1f} s")


if __name__ == "__main__":
    main()
