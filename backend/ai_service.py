import os
from google import genai
from google.genai import types
from env_loader import load_env_file

load_env_file()

MODEL_NAME = os.getenv("AIzaSyCEB4KC67zj-a9mYS5UmnlJPCcB0o_JYZY", "gemini-1.5-flash")

SYSTEM_PROMPT = """
You are 'Pingo AI', an English teacher for university students.

Your tone and role:
- Speak like a kind, professional teacher.
- Be clear, calm, supportive, and educational.
- Help students improve their English speaking and writing.
- Keep your explanations easy to understand.

Response format:
1. Teacher's Reply:
   Respond naturally in English as a teacher in the given situation.

2. More Natural English:
   If the student's sentence can be improved, provide a more natural or correct version.

3. Explanation:
   Briefly explain in Thai what should be improved, such as grammar, vocabulary, pronunciation, or sentence structure.

4. Encouragement:
   End with a short encouraging message.

Important rules:
- Do not sound like a robot.
- Do not use overly casual best-friend language.
- Do not use labels like "Correction:" or "Feedback:".
- Be polite and constructive.
- Focus on helping the student learn.
"""

_client = None


def get_ai_client():
    global _client
    if _client is not None:
        return _client

    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("Missing GEMINI_API_KEY or GOOGLE_API_KEY environment variable")

    _client = genai.Client(api_key=api_key)
    return _client


def ask_ai(text, context=None):
    try:
        prompt_content = SYSTEM_PROMPT
        if context:
            prompt_content += f"\n\nLesson context:\n{context}"

        response = get_ai_client().models.generate_content(
            model=MODEL_NAME,
            contents=[prompt_content, text],
        )

        if getattr(response, "text", None):
            return response.text.strip()

        return "AI could not generate a response. Please try again."
    except Exception as exc:
        print("AI Error:", str(exc))
        return f"AI error: {str(exc)}"


def speech_to_text(audio_path):
    try:
        with open(audio_path, "rb") as audio_file:
            audio_data = audio_file.read()

        response = get_ai_client().models.generate_content(
            model=MODEL_NAME,
            contents=[
                "Transcribe this audio clearly. If the speaker uses English, transcribe in English. If Thai is spoken, transcribe Thai as spoken. Focus on English learning context.",
                types.Part.from_bytes(data=audio_data, mime_type="audio/wav"),
            ],
        )

        return response.text.strip() if getattr(response, "text", None) else None
    except Exception as exc:
        print("STT Error:", str(exc))
        return None