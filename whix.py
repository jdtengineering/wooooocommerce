from time import sleep
from dateutil import parser
from datetime import datetime
from playsound import playsound
import requests
import json
import os
import sys

SOUND_FILENAME = "sound.wav"
LAST_ORDER_FILE = "last_order_wix.txt"  # own state file so this can run next to whoopify.py

# sound settings (24h)
no_sound_before = 11
no_sound_after = 18


def sound_allowed():
    """True on weekdays (Mon-Fri) between no_sound_before and no_sound_after."""
    now = datetime.now()
    return now.weekday() < 5 and no_sound_before <= now.hour < no_sound_after

# run relative to this file
os.chdir(os.path.dirname(os.path.abspath(__file__)))

# check local audio file
def _exists(fn):
    try:
        open(fn, "r").close()
        return True
    except IOError:
        return False

sound = _exists(SOUND_FILENAME) or None
if not sound: print("Audio file not found")

# load Wix keys
try:
    with open("wix_keys.json", "r") as f:
        keys = json.load(f)
        api_key = keys["api_key"]
        site_id = keys["site_id"]
except (IOError, KeyError, ValueError):
    print("wix_keys.json not found (or invalid).")
    print("See readme.md ('Configuring Wix') for how to create a Wix API key, then save it as:")
    print('  {"api_key": "your_api_key", "site_id": "your_site_id"}')
    sys.exit(1)

SEARCH_URL = "https://www.wixapis.com/ecom/v1/orders/search"
HEADERS = {
    "Authorization": api_key,  # raw API key, no "Bearer" prefix
    "wix-site-id": site_id,
    "Content-Type": "application/json",
}
SEARCH_BODY = {
    "search": {
        # APPROVED only: without this filter, unfinished checkouts (INITIALIZED) show up too
        "filter": {"status": "APPROVED"},
        "sort": [{"fieldName": "createdDate", "order": "DESC"}],
        "cursorPaging": {"limit": 1},
    }
}

# ensure state file exists
open(LAST_ORDER_FILE, "a+").close()

print("Started, checking for new Wix orders...")

def get_latest_order():
    """Fetch the single most recent approved order, or None."""
    r = requests.post(SEARCH_URL, headers=HEADERS, json=SEARCH_BODY, timeout=20)
    r.raise_for_status()
    orders = r.json().get("orders", [])
    return orders[0] if orders else None

while True:
    try:
        latest = get_latest_order()
        if latest:
            latest_created_str = latest["createdDate"]
            latest_created = parser.parse(latest_created_str)

            with open(LAST_ORDER_FILE, "r") as f:
                prev = (f.read() or "").strip()

            is_new = True
            if prev:
                try:
                    is_new = parser.parse(prev) < latest_created
                except ValueError:
                    is_new = True

            if is_new:
                print("new order!!!")
                if sound and sound_allowed():
                    playsound(SOUND_FILENAME)
                with open(LAST_ORDER_FILE, "w") as f:
                    f.write(latest_created_str)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 429:
            # Wix doesn't send a Retry-After header; their docs say wait a minute
            print("Wix rate limit hit, waiting 60 seconds...")
            sleep(60)
        else:
            print(f"HTTP error: {e} — response: {e.response.text if e.response is not None else ''}")
            print("error, trying again in 5 seconds...")
    except Exception as e:
        print(e)
        print("error, trying again in 5 seconds...")
    sleep(5)
