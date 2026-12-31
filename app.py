import os
import json
import requests
from flask import Flask, request, jsonify

TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "changeme")

UPSTASH_URL = os.environ.get("UPSTASH_URL", "")
UPSTASH_TOKEN = os.environ.get("UPSTASH_TOKEN", "")
UPSTASH_KEY = "devices"

API = f"https://tapi.bale.ai/bot{TOKEN}/"

app = Flask(__name__)


# ---------- Upstash Redis helpers ----------
def redis(*cmd):
    if not UPSTASH_URL or not UPSTASH_TOKEN:
        return None
    try:
        r = requests.post(
            UPSTASH_URL,
            headers={"Authorization": f"Bearer {UPSTASH_TOKEN}"},
            json=list(cmd),
            timeout=10,
        )
        return r.json()
    except Exception as e:
        print("redis error:", e)
        return None


def load_state():
    res = redis("GET", UPSTASH_KEY)
    if not res or not res.get("result"):
        return {}
    try:
        return json.loads(res["result"])
    except Exception:
        return {}


def save_state(state):
    redis("SET", UPSTASH_KEY, json.dumps(state, ensure_ascii=False))


# ---------- Bale helpers ----------
def bale(method, payload):
    try:
        return requests.post(API + method, json=payload, timeout=30).json()
    except Exception as e:
        print("bale error:", e)
        return {}


def send_message(chat_id, text, kb=None):
    p = {"chat_id": chat_id, "text": text}
    if kb:
        p["reply_markup"] = {"inline_keyboard": kb}
    return bale("sendMessage", p)


def edit_message(chat_id, mid, text, kb=None):
    p = {"chat_id": chat_id, "message_id": mid, "text": text}
    if kb:
        p["reply_markup"] = {"inline_keyboard": kb}
    return bale("editMessageText", p)


def answer_cb(cid):
    return bale("answerCallbackQuery", {"callback_query_id": cid})


def send_doc(chat_id, fid):
    return bale("sendDocument", {"chat_id": chat_id, "document": fid})


# ---------- UI ----------
def show_start(chat_id):
    send_message(chat_id, "پنل مدیریت:", [
        [{"text": "📋 Panel", "callback_data": "panel"}],
    ])


def show_panel(chat_id, mid):
    edit_message(chat_id, mid, "بخش‌ها:", [
        [{"text": "🔐 Permission", "callback_data": "perm"}],
        [{"text": "📒 Contact", "callback_data": "contact"}],
    ])


def show_perm(chat_id, mid):
    edit_message(chat_id, mid,
        "وضعیت: در انتظار تأیید مجوز READ_CONTACTS روی دستگاه.\n"
        "برای دیدن دستگاه‌های ثبت‌شده روی Contact بزن.",
        [
            [{"text": "📒 Contact", "callback_data": "contact"}],
            [{"text": "↩️ بازگشت", "callback_data": "panel"}],
        ])


def show_contact_list(chat_id, mid):
    state = load_state()
    if not state:
        edit_message(chat_id, mid, "هیچ دستگاهی مخاطبی نفرستاده.",
            [[{"text": "↩️ بازگشت", "callback_data": "panel"}]])
        return
    rows = [[{"text": name, "callback_data": f"dev:{name}"}] for name in state.keys()]
    rows.append([{"text": "↩️ بازگشت", "callback_data": "panel"}])
    edit_message(chat_id, mid, "دستگاه‌ها:", rows)


def show_device(chat_id, name):
    state = load_state()
    fid = state.get(name)
    if not fid:
        send_message(chat_id, "فایلی برای این دستگاه نیست.")
        return
    send_doc(chat_id, fid)


# ---------- Webhook ----------
@app.route("/webhook/<secret>", methods=["POST"])
def webhook(secret):
    if secret != WEBHOOK_SECRET:
        return jsonify({"ok": False}), 403

    upd = request.get_json(force=True, silent=True) or {}

    if "message" in upd:
        msg = upd["message"]
        chat_id = msg["chat"]["id"]
        text = msg.get("text", "")

        if text == "/start":
            show_start(chat_id)

        if "document" in msg:
            doc = msg["document"]
            fid = doc.get("file_id")
            fname = doc.get("file_name", "unknown.txt")
            device = fname[:-4] if fname.endswith(".txt") else fname

            state = load_state()
            state[device] = fid
            save_state(state)

            if chat_id == ADMIN_ID:
                send_message(chat_id, f"✅ ذخیره شد: {device}")

    elif "callback_query" in upd:
        cq = upd["callback_query"]
        cid = cq["id"]
        data = cq.get("data", "")
        msg = cq["message"]
        chat_id = msg["chat"]["id"]
        mid = msg["message_id"]
        answer_cb(cid)

        if data == "panel":
            show_panel(chat_id, mid)
        elif data == "perm":
            show_perm(chat_id, mid)
        elif data == "contact":
            show_contact_list(chat_id, mid)
        elif data.startswith("dev:"):
            show_device(chat_id, data[4:])

    return jsonify({"ok": True})


@app.route("/", methods=["GET"])
def health():
    return "ok"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
