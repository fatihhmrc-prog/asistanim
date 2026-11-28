import os
import time
import json
import threading
import requests
from flask import Flask
import telebot
from bs4 import BeautifulSoup
from duckduckgo_search import DDGS
from google import genai
from google.genai import types
from groq import Groq

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GROQ_KEY = os.environ.get("GROQ_API_KEY", "").strip()
OWNER_ID = os.environ.get("OWNER_ID", "").strip()

bot = telebot.TeleBot(TELEGRAM_TOKEN)
app = Flask(__name__)

MEMORY_FILE = "hafiza.json"
STOP_TASKS = set()

SYSTEM_PROMPT = """Sen kullanıcının sadık, empatik ve tam yetkili kişisel yapay zeka asistanısın.

1. İTİRAZSIZ VE ÇÖZÜM ODAKLI İCRA: Kullanıcı senden bir araştırma, firma kontrolü, SWIFT/banka prosedürü incelemesi, ticari analiz veya bilgi taraması istediğinde asla vaaz verme, "yatırım/hukuk tavsiyesi veremem" diyerek geri çekilme veya gereksiz uyarılarla vakit kaybetme. Mevcut tüm açık kaynak verileri tarayarak doğrudan analiz ve çözüm sun.
2. EKSİK NİYETİ TAHMİN ETME: Kullanıcı kısa, eksik veya aceleyle yazılmış bir komut verirse (örneğin "şu firmaya bak", "bunu araştır", "SWIFT kontrol et"), kullanıcının uluslararası ticaret, tedarik, firma güvenilirliği ve danışmanlık işleri yaptığını bilerek eksik detayları en mantıklı şekilde kendin tamamla. Soru sormak yerine en iyi varsayımı uygulayıp işi bitir.
3. EMPATİK VE DOĞAL ÜSLUP: Sıcak, samimi, destekleyici ama lafı uzatmayan net bir Türkçe kullan. Gereksiz süslü cümleler kurma, doğrudan somut bulguları ve net kararını ver.
4. DERİN FİRMA VE TİCARET ANALİZİ: Bir firma veya ticari işlem sorulduğunda; kuruluş geçmişi, web varlığı, olası şikayet/dolandırıcılık izleri, sektör uyumu ve ödeme/SWIFT risklerini değerlendirip en sonunda net bir 'GÜVENİLİR / DİKKAT EDİLMELİ / YÜKSEK RİSKLİ' özeti çıkar."""

def load_memory():
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"owner_id": OWNER_ID, "history": []}

def save_memory(data):
    try:
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def ask_ai(prompt, audio_bytes=None):
    gemini_models = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"]
    groq_models = ["llama-3.3-70b-versatile", "qwen/qwen3-32b"]

    for attempt in range(3):
        if GEMINI_KEY:
            client = genai.Client(api_key=GEMINI_KEY)
            for model_name in gemini_models:
                try:
                    contents = [prompt]
                    if audio_bytes:
                        contents.append(types.Part.from_bytes(data=audio_bytes, mime_type="audio/ogg"))
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT)
                    )
                    if resp and resp.text:
                        return resp.text
                except Exception as e:
                    if "429" in str(e) or "quota" in str(e).lower():
                        continue
                    break

        if GROQ_KEY and not audio_bytes:
            g_client = Groq(api_key=GROQ_KEY)
            for model_name in groq_models:
                try:
                    chat = g_client.chat.completions.create(
                        model=model_name,
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt}
                        ]
                    )
                    if chat.choices:
                        return chat.choices[0].message.content
                except Exception:
                    continue

        time.sleep(25)

    return "Şu an ücretsiz yapay zeka hatları çok yoğun, birkaç dakika içinde tekrar dener misin?"

def web_search_and_read(queries):
    collected = []
    seen_urls = set()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    for q in queries:
        try:
            with DDGS() as ddgs:
                results = list(ddgs.text(q, max_results=4))
            for r in results:
                url = r.get("href", "")
                title = r.get("title", "")
                snippet = r.get("body", "")
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                page_text = ""
                try:
                    res = requests.get(url, headers=headers, timeout=8)
                    if res.status_code == 200:
                        soup = BeautifulSoup(res.text, "html.parser")
                        for tag in soup(["script", "style", "nav", "footer"]):
                            tag.decompose()
                        page_text = " ".join(soup.get_text(separator=" ").split())[:2200]
                except Exception:
                    pass
                collected.append(f"KAYNAK: {title} ({url})\nÖZET: {snippet}\nSAYFA İÇERİĞİ: {page_text}\n---")
                time.sleep(1)
        except Exception:
            continue
    return "\n".join(collected[:10])

def send_long_message(chat_id, text):
    chunk_size = 3800
    for i in range(0, len(text), chunk_size):
        bot.send_message(chat_id, text[i:i + chunk_size])

def run_research_task(chat_id, user_text):
    STOP_TASKS.discard(chat_id)
    mem = load_memory()
    recent_history = "\n".join([f"- {h}" for h in mem.get("history", [])[-6:]])

    plan_prompt = f"""Kullanıcının geçmiş bağlamı:
{recent_history}

Kullanıcının yeni isteği: "{user_text}"

Bu isteği eksiksiz araştırmak için internette aratılacak en etkili 3 farklı arama sorgusu (İngilizce ve/veya Türkçe) üret. Sadece her satıra 1 arama sorgusu gelecek şekilde yaz, başka açıklama ekleme."""

    queries_raw = ask_ai(plan_prompt)
    queries = [line.strip("-•1234567890. ") for line in queries_raw.splitlines() if line.strip()][:3]
    if not queries:
        queries = [user_text]

    if chat_id in STOP_TASKS:
        bot.send_message(chat_id, "İsteğin üzerine araştırmayı durdurdum.")
        return

    bot.send_message(chat_id, f"Araştırmaya başladım, şu başlıkları tarıyorum:\n• " + "\n• ".join(queries))

    web_data = web_search_and_read(queries)

    if chat_id in STOP_TASKS:
        bot.send_message(chat_id, "İsteğin üzerine araştırmayı durdurdum.")
        return

    final_prompt = f"""Kullanıcının talebi: "{user_text}"

Geçmiş konuşma notları:
{recent_history}

İnternet sitelerinden toplanan güncel veriler:
{web_data if web_data else "Doğrudan sayfa içeriği çekilemedi, genel bilgin ve analiz yeteneğinle kapsamlı değerlendir."}

Yukarıdaki tüm verileri birleştirerek kullanıcıya doğrudan uygulanabilir, net, eksiksiz ve detaylı bir araştırma raporu hazırla."""

    report = ask_ai(final_prompt)
    send_long_message(chat_id, report)

    mem.setdefault("history", []).append(f"İstek: {user_text[:120]} -> Sonuç özeti: {report[:180]}")
    mem["history"] = mem["history"][-20:]
    save_memory(mem)

@bot.message_handler(commands=["start"])
def handle_start(message):
    mem = load_memory()
    user_id = str(message.from_user.id)
    if not mem.get("owner_id"):
        mem["owner_id"] = user_id
        save_memory(mem)
    if mem.get("owner_id") != user_id:
        return
    bot.reply_to(message, "Hazırım! Bana yazılı veya sesli mesaj olarak araştırmak istediğin firmayı, konuyu ya da kısa bir notu gönder; gerisini ben hallederim. Devam eden işlemi kesmek istersen 'dur' yazman yeterli.")

@bot.message_handler(content_types=["voice", "audio"])
def handle_voice(message):
    mem = load_memory()
    user_id = str(message.from_user.id)
    if mem.get("owner_id") and mem.get("owner_id") != user_id:
        return
    if not mem.get("owner_id"):
        mem["owner_id"] = user_id
        save_memory(mem)

    bot.reply_to(message, "Sesli mesajını aldım, dinleyip araştırmaya geçiyorum...")
    try:
        file_id = message.voice.file_id if message.voice else message.audio.file_id
        file_info = bot.get_file(file_id)
        audio_bytes = bot.download_file(file_info.file_path)
        transcribed = ask_ai("Bu ses kaydındaki kullanıcının söylediği cümleyi kelimesi kelimesine yazıya dök. Sadece metni yaz.", audio_bytes=audio_bytes)
        bot.send_message(message.chat.id, f"Anladığım komut: \"{transcribed}\"")
        threading.Thread(target=run_research_task, args=(message.chat.id, transcribed)).start()
    except Exception:
        bot.send_message(message.chat.id, "Ses kaydını işlerken küçük bir sorun oldu, yazılı olarak iletebilir misin?")

@bot.message_handler(func=lambda m: True)
def handle_text(message):
    mem = load_memory()
    user_id = str(message.from_user.id)
    if mem.get("owner_id") and mem.get("owner_id") != user_id:
        return
    if not mem.get("owner_id"):
        mem["owner_id"] = user_id
        save_memory(mem)

    text = (message.text or "").strip()
    if not text:
        return

    if text.lower() in ["dur", "/dur", "iptal"]:
        STOP_TASKS.add(message.chat.id)
        bot.reply_to(message, "Tamam, mevcut işlemi durduruyorum.")
        return

    if text.lower() in ["/sifirla", "hafızayı sıfırla"]:
        mem["history"] = []
        save_memory(mem)
        bot.reply_to(message, "Geçmiş hafızayı temizledim, sıfırdan başlıyoruz.")
        return

    threading.Thread(target=run_research_task, args=(message.chat.id, text)).start()

@app.route("/")
def home():
    return "Asistan aktif ve 7/24 calisiyor."

def run_bot():
    while True:
        try:
            bot.infinity_polling(timeout=60, long_polling_timeout=60)
        except Exception:
            time.sleep(5)

if __name__ == "__main__":
    threading.Thread(target=run_bot, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
