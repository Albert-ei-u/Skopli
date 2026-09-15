import os
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

# We will grab the first Gemini key from your .env
gemini_keys = os.environ.get("GEMINI_API_KEYS", "").split(",")
if not gemini_keys or not gemini_keys[0]:
    print("No Gemini keys found in .env")
    exit(1)

genai.configure(api_key=gemini_keys[0].strip())

models_to_test = [
    "models/gemini-2.5-flash",
    "models/gemini-2.5-pro",
    "models/gemini-2.0-flash",
    "models/gemini-2.0-flash-001",
    "models/gemini-2.0-flash-lite-001",
    "models/gemini-2.0-flash-lite",
    "models/gemini-2.5-flash-preview-tts",
    "models/gemini-2.5-pro-preview-tts",
    "models/gemma-3-1b-it",
    "models/gemma-3-4b-it",
    "models/gemma-3-12b-it",
    "models/gemma-3-27b-it",
    "models/gemma-3n-e4b-it",
    "models/gemma-3n-e2b-it",
    "models/gemma-4-26b-a4b-it",
    "models/gemma-4-31b-it",
    "models/gemini-flash-latest",
    "models/gemini-flash-lite-latest",
    "models/gemini-pro-latest",
    "models/gemini-2.5-flash-lite",
    "models/gemini-2.5-flash-image",
    "models/gemini-3-pro-preview",
    "models/gemini-3-flash-preview",
    "models/gemini-3.1-pro-preview",
    "models/gemini-3.1-pro-preview-customtools",
    "models/gemini-3.1-flash-lite-preview",
    "models/gemini-3-pro-image-preview",
    "models/nano-banana-pro-preview",
    "models/gemini-3.1-flash-image-preview",
    "models/lyria-3-clip-preview",
    "models/lyria-3-pro-preview",
    "models/gemini-robotics-er-1.5-preview",
    "models/gemini-2.5-computer-use-preview-10-2025",
    "models/deep-research-pro-preview-12-2025",
    "models/gemini-embedding-001",
    "models/gemini-embedding-2-preview",
    "models/aqa",
    "models/imagen-4.0-generate-001",
    "models/imagen-4.0-ultra-generate-001",
    "models/imagen-4.0-fast-generate-001",
    "models/veo-2.0-generate-001",
    "models/veo-3.0-generate-001",
    "models/veo-3.0-fast-generate-001",
    "models/veo-3.1-generate-preview",
    "models/veo-3.1-fast-generate-preview",
    "models/veo-3.1-lite-generate-preview",
    "models/gemini-2.5-flash-native-audio-latest",
    "models/gemini-2.5-flash-native-audio-preview-09-2025",
    "models/gemini-2.5-flash-native-audio-preview-12-2025",
    "models/gemini-3.1-flash-live-preview"
]

successful_models = []

print("Starting to test models. This might take a minute...")
for model_name in models_to_test:
    try:
        model = genai.GenerativeModel(model_name)
        # We try a very simple generation to see if it responds without 404
        response = model.generate_content("hello")
        print(f"[SUCCESS] {model_name}")
        successful_models.append(model_name)
    except Exception as e:
        error_msg = str(e)[:50]
        print(f"[FAILED] {model_name} -> {error_msg}...")

# Write successful models to file
output_file = "successful_gemini_models.txt"
with open(output_file, "w") as f:
    f.write("--- Successful Gemini Models for this API Key ---\n")
    for m in successful_models:
        f.write(f"{m}\n")
        
print(f"\nDone! Found {len(successful_models)} working models. Saved to {output_file}.")
