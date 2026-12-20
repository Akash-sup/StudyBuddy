"""StudyBuddy AI - Streamlit app that turns lecture notes into a summary,
flashcards or a quiz using a Large Language Model served by Groq."""
import json
import os
import time

import streamlit as st
from dotenv import load_dotenv
import groq
from groq import Groq

load_dotenv(override=True)  # .env wins over stale system variables
MODEL = os.getenv("MODEL", "openai/gpt-oss-120b")
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL", "").strip()  # used if MODEL is busy

# Rate limit (429), server errors (5xx), timeouts: worth trying another model.
BUSY_ERRORS = (groq.RateLimitError, groq.InternalServerError, groq.APIConnectionError)

SYSTEM = (
    "You are a helpful university tutor. Use ONLY the notes provided by the "
    "student. If the notes are too thin, say less rather than inventing facts. "
    "Respond with valid JSON only: no markdown, no commentary."
)

# Prompt engineering: one task description + strict output schema per mode.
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


def parse_json(text: str) -> dict:
    """Parse model output, tolerating accidental ```json fences."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    return json.loads(text)


@st.cache_resource
def get_client() -> Groq:
    """Create the Groq client once and reuse it on every request.
    The SDK itself retries rate-limit and server errors with a short back-off."""
    return Groq(api_key=os.getenv("GROQ_API_KEY", ""), max_retries=3, timeout=60)


def call_model(model: str, contents: str) -> str:
    extra = {}
    if model.startswith("openai/gpt-oss"):
        extra["reasoning_effort"] = "low"  # short hidden reasoning = faster answers
    resp = get_client().chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": contents}],
        response_format={"type": "json_object"},  # forces valid JSON output
        max_completion_tokens=3000,  # includes the model's reasoning tokens
        temperature=0.3,  # low = more consistent, fewer made-up details
        **extra,
    )
    return resp.choices[0].message.content


def generate(mode: str, notes: str) -> tuple[dict, str]:
    """Returns (parsed JSON, name of the model that answered).
    If MODEL is rate-limited or down, tries FALLBACK_MODEL (limits are per model)."""
    contents = f"{PROMPTS[mode]}\n\nNOTES:\n{notes[:12000]}"
    models = [MODEL] + ([FALLBACK_MODEL] if FALLBACK_MODEL and FALLBACK_MODEL != MODEL else [])
    for i, model in enumerate(models):
        try:
            return parse_json(call_model(model, contents)), model
        except BUSY_ERRORS:
            if i == len(models) - 1:
                raise


def show_summary(r: dict):
    st.subheader(r.get("title", "Summary"))
    for b in r.get("bullets", []):
        st.markdown(f"- {b}")
    st.markdown("**Key terms**")
    for t in r.get("keyTerms", []):
        st.markdown(f"- **{t['term']}**: {t['def']}")


def show_cards(cards: list):
    if not cards:
        st.warning("No cards returned.")
        return
    i = st.session_state.card_i % len(cards)
    flipped = st.session_state.card_flip
    st.info(cards[i]["a"] if flipped else cards[i]["q"])
    st.caption(f"Card {i + 1} of {len(cards)} · {'answer' if flipped else 'question'}")
    c1, c2, c3 = st.columns(3)
    if c1.button("← Previous", use_container_width=True):
        st.session_state.card_i, st.session_state.card_flip = i - 1, False
        st.rerun()
    if c2.button("Flip", use_container_width=True):
        st.session_state.card_flip = not flipped
        st.rerun()
    if c3.button("Next →", use_container_width=True):
        st.session_state.card_i, st.session_state.card_flip = i + 1, False
        st.rerun()


def show_quiz(questions: list):
    score = answered = 0
    for n, q in enumerate(questions):
        st.markdown(f"**{n + 1}. {q['q']}**")
        pick = st.radio("Choose one", q["options"], index=None,
                        key=f"quiz_{n}", label_visibility="collapsed")
        if pick is not None:
            answered += 1
            if q["options"].index(pick) == q["answer"]:
                score += 1
                st.success("Correct! " + q.get("why", ""))
            else:
                st.error(f"Not quite. Answer: {q['options'][q['answer']]}. " + q.get("why", ""))
        st.divider()
    st.metric("Score", f"{score} / {len(questions)}")
    if answered == len(questions) and questions:
        st.balloons()


# ---------------------------- UI ----------------------------
st.set_page_config(page_title="StudyBuddy AI", page_icon="📚")
st.title("📚 StudyBuddy AI")
st.write("Paste lecture notes or a textbook passage. An LLM turns it into a "
         "summary, flashcards or a quiz.")

if not os.getenv("GROQ_API_KEY"):
    st.error("GROQ_API_KEY is missing. Add it to a .env file (see README) and restart.")
    st.stop()

st.text_area("Your notes", key="notes", height=200,
             placeholder="Paste your notes here (a few paragraphs works best)...")
st.button("Try sample text", on_click=lambda: st.session_state.update(notes=SAMPLE))
mode = st.radio("Output", list(PROMPTS), horizontal=True)

if st.button("Generate", type="primary"):
    notes = st.session_state.get("notes", "").strip()
    if len(notes) < 40:
        st.warning("Please paste a bit more text first.")
    else:
        with st.spinner("Thinking..."):
            try:
                t0 = time.perf_counter()
                st.session_state.result, used = generate(mode, notes)
                st.session_state.result_info = (used, time.perf_counter() - t0)
                st.session_state.result_mode = mode
                st.session_state.card_i, st.session_state.card_flip = 0, False
                for k in [k for k in st.session_state if str(k).startswith("quiz_")]:
                    del st.session_state[k]
            except json.JSONDecodeError:
                st.error("The model returned an unexpected format. Try again.")
            except BUSY_ERRORS:
                st.error("The AI service is busy or rate-limited. Please try again in a minute.")
            except groq.AuthenticationError:
                st.error("GROQ_API_KEY was rejected. Check the key in your .env file.")
            except Exception as e:  # network, auth...
                st.error(f"AI request failed: {e}")

result = st.session_state.get("result")
if result:
    used, secs = st.session_state.get("result_info", (MODEL, 0.0))
    st.caption(f"Generated by {used} in {secs:.1f} s"
               + (" (backup model)" if used != MODEL else ""))
    shown = st.session_state.result_mode
    if shown == "Summary":
        show_summary(result)
    elif shown == "Flashcards":
        show_cards(result.get("cards", []))
    else:
        show_quiz(result.get("questions", []))

st.caption("AI can make mistakes. Check the output against your course material.")
