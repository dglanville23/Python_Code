import requests
import time
import datetime
from openai import OpenAI
from moviepy.editor import *
from PIL import Image, ImageDraw, ImageFont

# ==========================
# CONFIG
# ==========================

OPENAI_API_KEY = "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"
DID_EMAIL = "patrick.glanville@gmail.com"
DID_API_KEY = "cGF0cmljay5nbGFudmlsbGVAZ21haWwuY29t:TK8aRBTEYMN582Urh1209"

MALE_IMAGE_URL = "https://i.postimg.cc/26Vx9BzB/Derick-G.jpg"
FEMALE_IMAGE_URL = "https://i.postimg.cc/HkGmzQ9z/Georgette-H.jpg"

MALE_NAME = "Derick Glanville"
FEMALE_NAME = "Georgette Hemmings Glanville"

VIDEO_LENGTH_SECONDS = 90

WIDTH = 1280
HEIGHT = 720

client = OpenAI(api_key=OPENAI_API_KEY)

TODAY = str(datetime.date.today())
FINAL_OUTPUT = f"Global_Pulse_{TODAY}.mp4"

# ==========================
# INTRO IMAGE (No ImageMagick)
# ==========================

def create_intro_clip():

    img = Image.new("RGB", (WIDTH, HEIGHT), (15, 25, 60))
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 100)
    except:
        font = ImageFont.load_default()

    text = "GLOBAL PULSE DAILY"

    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]

    draw.text(((WIDTH - w) / 2, HEIGHT / 3),
              text,
              font=font,
              fill="white")

    file_name = "intro.png"
    img.save(file_name)

    return ImageClip(file_name).set_duration(3).fadein(1).fadeout(1)

# ==========================
# LOWER THIRD
# ==========================

def create_lower_third(name):

    img = Image.new("RGBA", (WIDTH, 120), (0, 0, 0, 180))
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 50)
    except:
        font = ImageFont.load_default()

    draw.text((60, 30), name, font=font, fill="white")

    file_name = f"lower_{name.replace(' ','_')}.png"
    img.save(file_name)

    return file_name

# ==========================
# SCRIPT GENERATION
# ==========================

def generate_script():

    approx_words = int(VIDEO_LENGTH_SECONDS * 2.5)

    prompt = f"""
    Create a professional two-anchor news broadcast script.

    Requirements:
    - No speaker labels.
    - No Anchor1, Anchor2, or special symbols.
    - Output EXACTLY 6 paragraphs separated by blank lines.
    - Paragraph 1: Introduction
    - Paragraph 2: Major global or U.S. headline
    - Paragraph 3: Africa-focused segment (politics, economy, innovation, or culture)
    - Paragraph 4: Global markets, business, or technology update
    - Paragraph 5: Jamaica-focused segment (economy, tourism, development, culture, or diaspora impact)
    - Paragraph 6: Strong closing line

    Tone:
    Confident, warm, professional broadcast presence.
    Delivery should reflect global awareness with cultural intelligence and respect.
    Slight natural rhythm in phrasing.
    Clear, authoritative delivery.

    Approximate word count: {approx_words}
    """

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}]
    )

    return response.choices[0].message.content.strip()# ==========================
# CREATE D-ID CLIP
# ==========================

def create_clip(text, image_url, voice_id, index):

    url = "https://api.d-id.com/talks"

    headers = {
        "Authorization": f"Basic {DID_API_KEY}",
        "Content-Type": "application/json"
    }

    payload = {
        "source_url": image_url,
        "script": {
            "type": "text",
            "input": text,
            "provider": {
                "type": "microsoft",
                "voice_id": voice_id
            }
        }
    }

    response = requests.post(url, json=payload, headers=headers)

    if response.status_code != 201:
        print("Error:", response.text)
        return None

    talk_id = response.json()["id"]

    while True:
        poll = requests.get(
            f"https://api.d-id.com/talks/{talk_id}",
            headers={"Authorization": f"Basic {DID_API_KEY}"}
        )

        data = poll.json()
        status = data.get("status")
        print(f"Clip {index}:", status)

        if status == "done":
            video_url = data["result_url"]
            file_name = f"clip_{index}.mp4"

            video_data = requests.get(video_url).content
            with open(file_name, "wb") as f:
                f.write(video_data)

            return file_name

        if status == "error":
            return None

        time.sleep(5)

# ==========================
# MAIN
# ==========================

if __name__ == "__main__":

    script = generate_script()
    sections = [s.strip() for s in script.split("\n\n") if s.strip()]

    clips = []

    intro = create_intro_clip()
    clips.append(intro)

    for i, section in enumerate(sections):

        if i % 2 == 0:
            image = MALE_IMAGE_URL
            voice = "en-US-DavisNeural"
            name = MALE_NAME
        else:
            image = FEMALE_IMAGE_URL
            voice = "en-US-JennyNeural"
            name = FEMALE_NAME

        clip_file = create_clip(section, image, voice, i)

        if clip_file:
            base_clip = VideoFileClip(clip_file)

            lower_img = create_lower_third(name)
            lower_clip = (
                ImageClip(lower_img)
                .set_duration(base_clip.duration)
                .set_position(("left", HEIGHT - 120))
                .fadein(0.5)
            )

            composed = CompositeVideoClip([base_clip, lower_clip])
            clips.append(composed.crossfadein(1))

    final = concatenate_videoclips(clips, method="compose")

    final.write_videofile(
        FINAL_OUTPUT,
        codec="libx264",
        audio_codec="aac"
    )

    print("Final video saved as:", FINAL_OUTPUT)
