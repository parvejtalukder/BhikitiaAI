import os
import requests
from flask import Flask, request, jsonify
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)

GREAT_API = os.getenv("GREAT_API")
SYSTEM_PROMPT = os.getenv("SYSTEM_PROMPT")
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN")
PAGE_ACCESS_TOKEN = os.getenv("PAGE_ACCESS_TOKEN")

def send_message(recipient_id, text):
    url = "https://graph.facebook.com/v18.0/me/messages"

    params = {
        "access_token": PAGE_ACCESS_TOKEN
    }

    payload = {
        "recipient": {"id": recipient_id},
        "message": {"text": text}
    }

    response = requests.post(url, params=params, json=payload)
    print("Send response:", response.json())

def split_message(text, limit=1500):
    parts = []
    while len(text) > limit:
        split_at = text.rfind("\n\n", 0, limit)

        if split_at == -1:
            split_at = text.rfind(". ", 0, limit)

        if split_at == -1:
            split_at = limit

        parts.append(text[:split_at].strip())
        text = text[split_at:].strip()

    parts.append(text)
    return parts

def search_bhikitia(query):
    try:
        base_url = "https://en.bhikitia.org/api.php"

        params = {
            "action": "opensearch",
            "search": query,
            "limit": 5,
            "format": "json"
        }

        res = requests.get(base_url, params=params)
        data = res.json()

        titles = data[1] if len(data) > 1 else []

        if not titles:
            return None

        clean_titles = []
        for t in titles:
            t_lower = t.lower()

            if any(x in t_lower for x in ["blog", "/", "arabic", "ne"]):
                continue

            clean_titles.append(t)

        if not clean_titles:
            clean_titles = titles

        best_title = clean_titles[0]

        print("Selected Bhikitia title:", best_title)

        content_params = {
            "action": "query",
            "format": "json",
            "prop": "extracts",
            "exintro": True,
            "explaintext": True,
            "titles": best_title
        }

        content_res = requests.get(base_url, params=content_params)
        content_data = content_res.json()

        pages = content_data["query"]["pages"]

        for page_id in pages:
            page = pages[page_id]
            if "extract" in page and page["extract"]:
                return page["extract"]

    except Exception as e:
        print("Bhikitia Error:", e)

    return None


def search_wikipedia(query):
    try:
        url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{query}"
        res = requests.get(url)

        if res.status_code == 200:
            data = res.json()

            title = data.get("title", "")
            description = data.get("description", "")
            extract = data.get("extract", "")
            link = data.get("content_urls", {}).get("desktop", {}).get("page", "")

            full_text = ""

            if title:
                full_text += f"{title}:\n"

            if description:
                full_text += f"{description}\n\n"

            if extract:
                full_text += extract + "\n\n"

            if link:
                full_text += f"Source: {link}"

            return full_text

    except Exception as e:
        print("Wiki Error:", e)

    return None


def make_answer(user_message):
    try:

        cleaned = user_message.lower().strip()
        prefixes = ["who is ", "what is ", "tell me about ", "history of "]
        for p in prefixes:
            if cleaned.startswith(p):
                cleaned = cleaned[len(p):]


        bhikitia_data = search_bhikitia(cleaned)
        wiki_data = search_wikipedia(cleaned)

        context = ""
        context = f"""
        Use Bhikitia as the main source. Use Wikipedia only if needed.

        Bhikitia Data:
        {bhikitia_data or "Not available"}

        Wikipedia Data:
        {wiki_data or "Not available"}
        """
        
        response = requests.post(
            url="https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {os.getenv('OPEN_API')}",  
                "Content-Type": "application/json",
                "HTTP-Referer": "http://localhost:5000",
                "X-Title": "Bhikitia Bot"
            },
            json={
                "model": "openai/gpt-3.5-turbo",
                "max_tokens": 500,
                "messages": [
                    {
                        "role": "system",
                        "content": (SYSTEM_PROMPT)
                    },
                    {
                        "role": "user",
                        "content": f"""
                        Write a high-quality encyclopedia-style answer.
                        
                        Rules:
                        - Use Bhikitia as primary source
                        - Use Wikipedia only if needed
                        - Write 3–5 paragraphs
                        - Each paragraph 2–3 sentences
                        - Keep tone natural but authoritative
                        - Avoid repetition
                        
                        Question:
                        {user_message}
                        
                        Context:
                        {context}
                        """
                    }
                ]
            }
        )

        print("STATUS:", response.status_code)
        print("RAW:", response.text)

        data = response.json()

        if "choices" in data:
            text = data["choices"][0]["message"]["content"]

            text = text.replace("###", "").replace("**", "")

            return text

        return "Bhikitia failed to respond, email us ai@bhikitia.org"

    except Exception as e:
        print("OpenRouter Error FULL:", e)
        return "We are temporarily unavailable."



@app.route("/webhook", methods=["GET"])
def verify():
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN:
        return challenge, 200
    return "Verification failed", 403


@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.json
    print("Incoming:", data)

    if data.get("object") == "page":
        for entry in data.get("entry", []):
            for msg in entry.get("messaging", []):

                sender_id = msg["sender"]["id"]

                if "message" in msg and "text" in msg["message"]:
                    user_text = msg["message"]["text"]

                    system_answer = make_answer(user_text)

                    parts = split_message(system_answer)

                    for part in parts:
                        send_message(sender_id, part)

    return "EVENT_RECEIVED", 200


if __name__ == "__main__":
    app.run(port=5000)
