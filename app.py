from flask import Flask, request, jsonify, send_from_directory
import openai
import os
from dotenv import load_dotenv
from flask_cors import CORS
import requests
import json
import re
import concurrent.futures
import random

app = Flask(__name__, static_folder='static')
CORS(app)

load_dotenv(override=True)

# Azure OpenAI Setup
openai.api_type = "azure"
openai.api_base = os.getenv("OPENAI_ENDPOINT")
openai.api_key = os.getenv("OPENAI_API_KEY")
openai.api_version = "2023-09-15-preview"
chatgpt_model = "gpt-35-turbo"

# Pixabay Setup
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY")

# Add route to serve the HTML file
@app.route('/')
def index():
    return send_from_directory('static', 'training.html')

def get_pixabay_image(query):
    """Fetch an image from Pixabay based on query"""
    try:
        url = "https://pixabay.com/api/"
        params = {
            'key': PIXABAY_API_KEY,
            'q': query,
            'image_type': 'photo',
            'orientation': 'horizontal',
            'safesearch': 'true',
            'per_page': 3
        }

        response = requests.get(url, params=params, timeout=3)
        data = response.json()

        if data.get('hits') and len(data['hits']) > 0:
            return data['hits'][0]['webformatURL']
        return None
    except Exception as e:
        print(f"Error fetching image for '{query}': {e}")
        return None


def fetch_image_for_slide(slide):
    """Helper function for parallel execution"""
    query = slide.get('visualCue', slide.get('title', ''))
    image_url = get_pixabay_image(query)
    slide['imageUrl'] = image_url
    return slide


@app.route("/generate_course", methods=["POST"])
def generate_course():
    try:
        data = request.get_json()
        topic = data.get("topic")

        if not topic:
            return jsonify({"error": "Missing topic"}), 400

        system_prompt = "You are an expert corporate trainer and instructional designer."

        user_prompt = f"""
        You are an AI course designer that creates **industrial workplace microlearning courses** for use inside an **EHS Safety App**.
        Create a **15-slide training course** for the topic: **{topic}**.

        Your content must be realistic, relatable, and based on actual workplace environments.

        Each slide must:
        - Be focused on practical industrial safety behavior.
        - Contain a **title** and **content** written in clear, conversational language (50–80 words).
        - Avoid emojis, emoticons, or icons in the text.
        - Contain a **visualCue** — a short description of a simple industrial graphic.
        - Do **not** include key takeaways anywhere except the final slide.

        **Template Requirement**
        For each slide, you must choose a template ID from the following list:
        - T1: Text Focused (dense procedures, intro)
        - T2: Image Full Width
        - T3: Text Left, Image Right
        - T4: Image Left, Text Right
        - T5: Motivational or visual impact slide
        - T6: MUST be used for all quiz slides only.

        **Quiz Requirements**
        Include 3–4 quiz questions total between slides 5–14.
        Each quiz slide must use 'T6'.

        At the **final slide (slide 15)**:
        - Provide 3–5 practical **Key Takeaways**.
        - End with a motivational closing line.
        - Template must be T5 or T1.

        Return ONLY the following JSON format:

        {{
          "courseTitle": "string",
          "slides": [
            {{
              "slideNumber": 1,
              "title": "string",
              "content": "string",
              "visualCue": "string",
              "templateId": "string",
              "quiz": {{
                "question": "string",
                "options": ["string", "string", "string", "string"],
                "answer": "string"
              }}
            }}
          ]
        }}
        """

        response = openai.ChatCompletion.create(
            engine=chatgpt_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.7,
            max_tokens=4000,
        )

        result_text = response["choices"][0]["message"]["content"].strip()

        json_match = re.search(r'\{.*\}', result_text, re.DOTALL)
        json_str = json_match.group(0) if json_match else result_text

        try:
            course_data = json.loads(json_str)
        except json.JSONDecodeError:
            clean_text = result_text.replace("```json", "").replace("```", "").strip()
            course_data = json.loads(clean_text)

        slides = course_data.get("slides", [])

        for slide in slides:
            quiz_block = slide.get("quiz")

            if quiz_block and quiz_block.get("question"):
                slide["templateId"] = "T6"
            else:
                slide["templateId"] = random.choice(["T1", "T2", "T3", "T4", "T5"])

        print("Fetching images in parallel...")

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            course_data['slides'] = list(executor.map(fetch_image_for_slide, slides))

        return jsonify(course_data)

    except Exception as e:
        print("Error:", e)
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    # Use PORT environment variable for Azure
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)