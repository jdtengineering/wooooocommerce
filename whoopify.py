from time import sleep
from dateutil import parser
from datetime import datetime
from playsound import playsound
import requests
import json
import os

SOUND_FILENAME = "sound.wav"
SPECIAL_SOUND_FILENAME = "special_sound.wav"
FAST_SHIPPING_FILENAME = "fast_sound.wav"
FAST_SPECIAL_SHIPPING_FILENAME = "fast_special_sound.wav"

sound = specialsound = fastsound = fastspecialsound = None

# sound settings (24h)
no_sound_before = 11
no_sound_after = 18

# if order total (excl. shipping) > magic_value → play special sound
magic_value = 250

# run relative to this file
os.chdir(os.path.dirname(os.path.abspath(__file__)))

# check local audio files
def _exists(fn):
    try:
        open(fn, "r").close()
        return True
    except IOError:
        return False

sound = _exists(SOUND_FILENAME) or None
if not sound: print("Audio file not found")
specialsound = _exists(SPECIAL_SOUND_FILENAME) or None
if not specialsound: print("Special audio file not found")
fastsound = _exists(FAST_SHIPPING_FILENAME) or None
if not fastsound: print("Fast shipping audio file not found")
fastspecialsound = _exists(FAST_SPECIAL_SHIPPING_FILENAME) or None
if not fastspecialsound: print("Fast special shipping audio file not found")

# load Shopify keys
with open("shopify_keys.json", "r") as f:
    keys = json.load(f)
    shop = keys["shop"].strip().replace("https://", "").replace("http://", "")
    access_token = keys["access_token"]

# Shopify settings
API_VERSION = "2024-10"  # works fine; Shopify keeps older versions active for a while
BASE = f"https://{shop}/admin/api/{API_VERSION}"

# ensure last_order.txt exists
open("last_order.txt", "a+").close()

print("Started, checking for new Shopify orders...")

def get_latest_order():
    """
    Fetch the single most recent order by created_at desc.
    Returns the order dict or None.
    """
    url = f"{BASE}/orders.json"
    # status=any to include open/closed/fulfilled; limit=1 newest first
    params = {
        "limit": 1,
        "status": "any",
        "order": "created_at desc",   # newest first
        "fields": ",".join([
            "id,created_at,cancelled_at,financial_status,shipping_lines,total_price,currency"
        ])
    }
    headers = {
        "X-Shopify-Access-Token": access_token,
        "Content-Type": "application/json",
    }
    r = requests.get(url, headers=headers, params=params, timeout=20)
    r.raise_for_status()
    data = r.json()
    orders = data.get("orders", [])
    return orders[0] if orders else None

def sum_shipping_lines(order):
    total = 0.0
    for sl in order.get("shipping_lines", []):
        # shipping_lines[].price is a string-decimal
        try:
            total += float(sl.get("price", "0") or "0")
        except ValueError:
            pass
    return total

def has_fast_shipping(order):
    """
    Keep your original heuristic: fast if method title doesn't include 'free'.
    """
    sl = order.get("shipping_lines", [])
    if not sl:
        return False
    title = (sl[0].get("title") or "").lower()
    return "free" not in title

def should_notify(order):
    """
    Mimic your Woo 'processing' check:
    - Not canceled
    - Financially valid: paid/partially_paid/authorized
    """
    if order.get("cancelled_at"):
        return False
    fs = (order.get("financial_status") or "").lower()
    return fs in {"paid", "partially_paid", "authorized"}

def play_sound_for(order):
    # totals
    try:
        total_price = float(order.get("total_price", "0") or "0")
    except ValueError:
        total_price = 0.0
    shipping_total = sum_shipping_lines(order)
    specialorder = (total_price - shipping_total) > magic_value
    fastshipping = has_fast_shipping(order)

    now_ok = no_sound_before <= datetime.now().hour < no_sound_after
    if not now_ok or not sound:
        return

    if fastshipping and fastsound:
        if specialorder and fastspecialsound:
            playsound(FAST_SPECIAL_SHIPPING_FILENAME)
        else:
            playsound(FAST_SHIPPING_FILENAME)
    elif specialorder and specialsound:
        playsound(SPECIAL_SOUND_FILENAME)
    else:
        playsound(SOUND_FILENAME)

while True:
    try:
        latest = get_latest_order()
        if latest:
            latest_created_str = latest["created_at"]
            latest_created = parser.parse(latest_created_str)

            # read previously seen timestamp
            with open("last_order.txt", "r") as f:
                prev = (f.read() or "").strip()

            is_new = False
            if prev:
                try:
                    is_new = parser.parse(prev) < latest_created
                except Exception:
                    # invalid previous value; treat as first run
                    is_new = True
            else:
                # first run
                is_new = True

            if is_new and should_notify(latest):
                print("new order!!!")
                play_sound_for(latest)
                with open("last_order.txt", "w") as f:
                    f.write(latest_created_str)
            # else:
            #     print("no new order... yet")
    except requests.HTTPError as e:
        print(f"HTTP error: {e} — response: {getattr(e, 'response', None) and getattr(e.response, 'text', '')}")
        print("error, trying again in 5 seconds...")
    except Exception as e:
        print(e)
        print("error, trying again in 5 seconds...")
    sleep(5)