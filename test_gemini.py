import os
import time
from dotenv import load_dotenv
from google import genai

load_dotenv(override=True)

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("Gemini API key not found!")
    raise SystemExit(1)

client = genai.Client(api_key=api_key)

for attempt in range(1, 4):
    try:
        print(f"Gemini connection attempt {attempt}/3...")

        response = client.models.generate_content(
            model="gemini-3.8-flash",
            contents="Reply: Gemini connected successfully"
        )

        print("\nGemini API connected successfully!")
        print(response.text)
        break

    except Exception as error:
        print("Gemini API error:", error)

        if attempt < 3:
            print("Waiting before retrying...")
            time.sleep(attempt * 10)
        else:
            print("All attempts failed. Try again later.")