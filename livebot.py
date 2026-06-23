import base64
import json
import time
import os
import asyncio
from hashlib import md5
import urllib.request

from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
from telegram import Bot
from telegram.ext import Application, CommandHandler, ContextTypes

# ==================== CONFIGURATION ====================
BOT_TOKEN = "6704057021:AAH16jkATbO4Ha-bk0-QIj9Oq6hw1Ir_8mk"
CHAT_ID = "8523310365"  # Your personal chat ID to receive live alerts
KEY = "cae7b808-8b1e-4f47-87a5-1a4b6a08030e"
URL = "https://www.trubet9.com/api/front/casino/data2?gtype=dt6"

# Files to manage data
HISTORY_FILE = "card_history.txt"
SEQUENCE_FILE = "sequence.txt"

# Pattern parameters
PATTERN_LENGTH = 3
# =======================================================

# API Request Headers
HEADERS = {
    "accept": "application/json, text/plain, */*",
    "accept-language": "en-US,en;q=0.9",
    "content-type": "application/json",
    "cookie": "g_token=s%3Acr72UkJkEEL4JqBy5__tvAxrExxXumGB.XlKfkwbUOaAOmOHVaZwx3FNZPcEN3SRLIV0xbxlGDyM; _cfuvid=VqL7Oiy0IGYhX.JuNX_Z6QyIFRTSMOi7Fnugg7scHaA-1782142509.1865222-1.0.1.1-4MXXIiA.3DOoQyZeY.0V6wQYCjpRqEzNTkA_IOMLuAo; cf_clearance=ToK1rH6LgCxfQxyfQXe6on.1mNQWKmgYzipnQa3Ajzg-1782145331-1.2.1.1-JacpsRp.gJtE.2CDrNaLC2vsqff.KL80c72O27naO2edlA.yKwfLzz0ZNxmzxrzdNiYvjyVd0DHOS2apmHqcKh9BQMCBMtuZ3V_bZXDp76tl3kvNtShWBNa93TR2bJmYH5Vl90JsP.Vi0V.ItuXAeakhf0mRBXdm0FG.4bt5QwqtGRGmBDdT.KYthHaVbPcv1xzHgCkeEfzL6KYP6.9FRu.aXI4_tEgGAwksUI5v9NoV_QiHZ4uwQeoq8MrPZ62TdkCcGq9BMfyEsKx1hyhi2I7E3Fr8YVAzqPyJPBQat73Uw3Cf5WdscPaiLDdNzjNJnGY12rwcsjPGarCMkbXv6Q",
    "origin": "https://www.trubet9.com",
    "priority": "u=1, i",
    "referer": "https://www.trubet9.com/casino/dt6",
    "sec-ch-ua": '"Google Chrome";v="149", "Chromium";v="149", "Not)A;Brand";v="24"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36"
}

POST_DATA = {"data": "U2FsdGVkX1/vXJIv7dQe34ws6lM8Fje80e1RfEuHRqo="}
ENCODED_DATA = json.dumps(POST_DATA).encode("utf-8")


def evp_bytes_to_key(password: bytes, salt: bytes, key_len: int = 32, iv_len: int = 16):
    dtot = b""
    d = b""
    while len(dtot) < key_len + iv_len:
        d = md5(d + password + salt).digest()
        dtot += d
    return dtot[:key_len], dtot[key_len:key_len + iv_len]


def decrypt_cryptojs(ciphertext_b64: str, passphrase: str) -> str:
    raw = base64.b64decode(ciphertext_b64)
    if not raw.startswith(b"Salted__"):
        raise ValueError("Not a recognized 'Salted__' OpenSSL/CryptoJS payload")
    salt = raw[8:16]
    ciphertext = raw[16:]
    key, iv = evp_bytes_to_key(passphrase.encode("utf-8"), salt)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    decrypted_padded = cipher.decrypt(ciphertext)
    decrypted = unpad(decrypted_padded, AES.block_size)
    return decrypted.decode("utf-8")


async def check_and_save_sequence(bot: Bot, new_card: str):
    """Parses history, updates files, and pushes alerts if a pattern loop matches."""
    history = []
    
    # Load past cards
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r") as f:
            for line in f:
                if "card:" in line:
                    card_part = line.split("card:")[-1].strip()
                    if card_part:
                        history.append(card_part)
                        
    history.append(new_card)
    
    # Save the card globally
    current_time = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(HISTORY_FILE, "a") as f:
        f.write(f"[{current_time}] card: {new_card}\n")

    if len(history) < (PATTERN_LENGTH * 2):
        return

    current_sequence = history[-PATTERN_LENGTH:]
    
    # Scan history for duplicates
    for i in range(len(history) - (PATTERN_LENGTH * 2) + 1):
        past_sequence = history[i:i + PATTERN_LENGTH]
        if past_sequence == current_sequence:
            sequence_str = " -> ".join(current_sequence)
            alert_msg = f"⚠️ [SEQUENCE FOUND] ⚠️\n\nPattern matched: {sequence_str}\nMatched index position: {i+1} in log history."
            
            print(alert_msg)
            # Log the hit to sequence tracking file
            with open(SEQUENCE_FILE, "a") as sf:
                sf.write(f"[{current_time}] Found Pattern: {sequence_str}\n")
                
            # Direct text alert to chat
            try:
                await bot.send_message(chat_id=CHAT_ID, text=alert_msg)
            except Exception as tg_err:
                print(f"Failed to send Telegram pattern alert: {tg_err}")
            break


async def monitor_api_loop(bot: Bot):
    """Independent engine tracking cards and pushing updates."""
    print("Live monitor system activated...")
    last_seen_card = None
    
    while True:
        try:
            req = urllib.request.Request(URL, data=ENCODED_DATA, headers=HEADERS, method="POST")
            # Run blocking HTTP request inside executor thread loop safely
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(None, lambda: urllib.request.urlopen(req).read())
            
            response_json = json.loads(response.decode("utf-8"))
            encrypted_payload = response_json.get("data")
            
            if encrypted_payload:
                plaintext = decrypt_cryptojs(encrypted_payload, KEY)
                decrypted_json = json.loads(plaintext)
                card_value = decrypted_json.get("data", {}).get("card")
                
                # Check target criteria rules
                if card_value and card_value != last_seen_card:
                    last_seen_card = card_value
                    
                    # Core condition check: Ignore "1 1" configuration instances completely
                    if card_value.strip() == "1 1":
                        continue
                        
                    # 1. Update terminal log output console
                    print(f"[{time.strftime('%H:%M:%S')}] Live Card: {card_value}")
                    
                    # 2. Push real-time status updates message directly to chat
                    try:
                        await bot.send_message(chat_id=CHAT_ID, text=f"🃏 Live Card Update: {card_value}")
                    except Exception as e:
                        print(f"Failed to push update alert to chat: {e}")
                        
                    # 3. Handle logging and check loops
                    await check_and_save_sequence(bot, card_value)
                    
        except Exception as e:
            print(f"API Loop Error encountered: {e}")
            
        await asyncio.sleep(2)


# ==================== TELEGRAM COMMAND HANDLERS ====================

async def handle_history_cmd(update, context: ContextTypes.DEFAULT_TYPE):
    """Sends the card_history.txt file to the user."""
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, 'rb') as doc:
            await update.message.reply_document(document=doc, filename=HISTORY_FILE, caption="Here is your complete card history log.")
    else:
        await update.message.reply_text("History file does not exist yet. Keep running the scanner.")


async def handle_seq_cmd(update, context: ContextTypes.DEFAULT_TYPE):
    """Sends the sequence list or sequence.txt file to the user."""
    if os.path.exists(SEQUENCE_FILE):
        with open(SEQUENCE_FILE, 'rb') as doc:
            await update.message.reply_document(document=doc, filename=SEQUENCE_FILE, caption="Here is your logged sequences file.")
    else:
        await update.message.reply_text("No repeating sequences have been detected or recorded yet.")

# ===================================================================

def main():
    # Build application instance
    app = Application.builder().token(BOT_TOKEN).build()
    
    # Bind commands
    app.add_handler(CommandHandler("history", handle_history_cmd))
    app.add_handler(CommandHandler("seq", handle_seq_cmd))
    
    # Extract structural bot dependency reference
    bot = app.bot
    
    # Establish asynchronous task configuration hook inside event framework loops
    loop = asyncio.get_event_loop()
    loop.create_task(monitor_api_loop(bot))
    
    print("Telegram Bot Framework listening online. Control execution via console.")
    app.run_polling()


if __name__ == "__main__":
    main()