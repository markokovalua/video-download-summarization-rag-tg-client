from client.utils.constants import OPEN_AI_API_KEY
from openai import AsyncOpenAI

client = AsyncOpenAI(api_key=OPEN_AI_API_KEY)

async def subtitles_summarize(subtitles_text):
    prompt = (
        "Analyze the provided YouTube subtitles and create a comprehensive summary. "
        "Follow these rules:\n"
        "1. LANGUAGE: Respond strictly in the language of the subtitles.\n"
        "2. STRUCTURE: Start with a brief overview (1-2 sentences), followed by key logical sections with bullet points.\n"
        "3. NO NOISE: Ignore advertisements, sponsorship segments, and calls to subscribe.\n"
        "4. KEY DATA: Extract important names, dates, technical terms, or links if mentioned.\n"
        "5. TONE: Maintain a professional and objective tone.\n\n"
        "6. CHARS COUNT: FINAL TEXT MUST HAVE 4096 CHARS .\n\n"
        f"Subtitles text: {subtitles_text}"
    )

    response = await client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=1000,
    )
    return response.choices[0].message.content