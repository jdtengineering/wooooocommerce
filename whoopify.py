from time import sleep
from dateutil import parser
from datetime import datetime, timedelta
from playsound import playsound
import requests
import json
import os
import threading

# playsound's Linux fallback shells out to another process with no timeout;
# if that ever hangs, it silently wedges the whole polling loop forever.
# Run it in a daemon thread and give up waiting after this long.
PLAYSOUND_TIMEOUT_SECONDS = 15

def safe_playsound(filename):
    t = threading.Thread(target=playsound, args=(filename,), daemon=True)
    t.start()
    t.join(PLAYSOUND_TIMEOUT_SECONDS)
    if t.is_alive():
        print(f"Warning: playsound({filename}) hung past {PLAYSOUND_TIMEOUT_SECONDS}s, moving on")

SOUND_FILENAME = "sound.wav"
SPECIAL_SOUND_FILENAME = "special_sound.wav"
FAST_SHIPPING_FILENAME = "fast_sound.wav"
FAST_SPECIAL_SHIPPING_FILENAME = "fast_special_sound.wav"
TIMETOSSER_SOUND_FILENAME = "timetosser_sound.wav"

# an order containing a product whose title/name contains this (case-insensitive)
# plays the timetosser sound, overriding the special/fast sounds
TIMETOSSER_KEYWORD = "timetosser"

sound = specialsound = fastsound = fastspecialsound = timetossersound = None

# sound settings (24h)
no_sound_before = 11
no_sound_after = 18


def sound_allowed():
    """True on weekdays (Mon-Fri) between no_sound_before and no_sound_after."""
    now = datetime.now()
    return now.weekday() < 5 and no_sound_before <= now.hour < no_sound_after

# fallback threshold if the product catalog was never fetched successfully:
# if order total (excl. shipping, in EUR) > magic_value → play special sound
magic_value = 250

# rates and catalog prices are refreshed daily; after a failed attempt
# wait an hour before trying again
REFRESH_SECONDS = 24 * 60 * 60
RETRY_SECONDS = 60 * 60

RATES_CACHE_FILE = "exchange_rates.json"
THRESHOLD_CACHE_FILE = "catalog_threshold.json"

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
timetossersound = _exists(TIMETOSSER_SOUND_FILENAME) or None
if not timetossersound: print("Timetosser audio file not found")

# load Shopify keys
with open("shopify_keys.json", "r") as f:
    keys = json.load(f)
    shop = keys["shop"].strip().replace("https://", "").replace("http://", "")
    access_token = keys["access_token"]

# Shopify settings
API_VERSION = "2024-10"  # works fine; Shopify keeps older versions active for a while
BASE = f"https://{shop}/admin/api/{API_VERSION}"
HEADERS = {
    "X-Shopify-Access-Token": access_token,
    "Content-Type": "application/json",
}

# ensure last_order.txt exists
open("last_order.txt", "a+").close()

# multiply an amount in currency X by rates_to_eur[X] to get EUR;
# fallback values in case the exchange rate API was never reachable
rates_to_eur = {
    "USD": 0.92,
    "AUD": 0.60,
    "GBP": 1.15,
    "CAD": 0.68,
    "CHF": 1.03,
    "JPY": 0.0060,
    "EUR": 1.00,
}

# cost of buying one of each product, in EUR; None → fall back to magic_value
threshold_eur = None

_rates_state = {"fetched_at": None, "retry_at": None}
_threshold_state = {"fetched_at": None, "retry_at": None}

# load caches from a previous run so a restart doesn't refetch everything
try:
    with open(RATES_CACHE_FILE) as f:
        _cache = json.load(f)
    _rates_state["fetched_at"] = parser.parse(_cache["fetched_at"])
    rates_to_eur = _cache["rates"]
except (IOError, ValueError, KeyError):
    pass

try:
    with open(THRESHOLD_CACHE_FILE) as f:
        _cache = json.load(f)
    _threshold_state["fetched_at"] = parser.parse(_cache["fetched_at"])
    threshold_eur = float(_cache["threshold_eur"])
except (IOError, ValueError, KeyError):
    pass

def _needs_refresh(state):
    now = datetime.now()
    if state["fetched_at"] and (now - state["fetched_at"]).total_seconds() < REFRESH_SECONDS:
        return False
    if state["retry_at"] and now < state["retry_at"]:
        return False
    return True

def convert_to_eur(amount, currency):
    rate = rates_to_eur.get(currency.upper())
    if rate is None:
        print(f"Unsupported currency: {currency}, using amount unconverted")
        return amount
    return amount * rate

def refresh_rates():
    """Fetch daily EUR exchange rates from the ECB (via the free frankfurter.dev API)."""
    global rates_to_eur
    if not _needs_refresh(_rates_state):
        return
    try:
        # canonical endpoint; api.frankfurter.app now 301-redirects here
        r = requests.get("https://api.frankfurter.dev/v1/latest", params={"base": "EUR"}, timeout=20)
        r.raise_for_status()
        # frankfurter returns EUR→X, we want X→EUR
        rates = {cur: 1.0 / rate for cur, rate in r.json()["rates"].items() if rate}
        rates["EUR"] = 1.0
        rates_to_eur = rates
        _rates_state["fetched_at"] = datetime.now()
        _rates_state["retry_at"] = None
        with open(RATES_CACHE_FILE, "w") as f:
            json.dump({"fetched_at": _rates_state["fetched_at"].isoformat(), "rates": rates}, f, indent=2)
        print(f"Updated exchange rates ({len(rates)} currencies)")
    except Exception as e:
        print(f"Could not update exchange rates ({e}), keeping previous rates")
        _rates_state["retry_at"] = datetime.now() + timedelta(seconds=RETRY_SECONDS)

def refresh_threshold():
    """
    Recompute the special order threshold daily: the price of buying
    one of each (active) product in the shop, converted to EUR.
    """
    global threshold_eur
    if not _needs_refresh(_threshold_state):
        return
    try:
        r = requests.get(f"{BASE}/shop.json", headers=HEADERS, timeout=20)
        r.raise_for_status()
        shop_currency = r.json()["shop"]["currency"]

        total = 0.0
        count = 0
        url = f"{BASE}/products.json"
        # active only (no drafts/archived), and published (no unlisted products)
        params = {"limit": 250, "status": "active", "published_status": "published", "fields": "id,variants"}
        while url:
            r = requests.get(url, headers=HEADERS, params=params, timeout=30)
            r.raise_for_status()
            for product in r.json().get("products", []):
                variants = product.get("variants") or []
                if not variants:
                    continue
                try:
                    total += float(variants[0].get("price") or "0")
                    count += 1
                except ValueError:
                    pass
            # cursor pagination: next page URL comes from the Link header
            url = r.links.get("next", {}).get("url")
            params = None  # the next URL already contains all query params

        threshold_eur = convert_to_eur(total, shop_currency)
        _threshold_state["fetched_at"] = datetime.now()
        _threshold_state["retry_at"] = None
        with open(THRESHOLD_CACHE_FILE, "w") as f:
            json.dump({
                "fetched_at": _threshold_state["fetched_at"].isoformat(),
                "threshold_eur": threshold_eur,
                "product_count": count,
                "shop_currency": shop_currency,
            }, f, indent=2)
        print(f"Updated special order threshold: EUR {threshold_eur:.2f} ({count} products)")
    except Exception as e:
        print(f"Could not update catalog prices ({e}), keeping previous threshold")
        _threshold_state["retry_at"] = datetime.now() + timedelta(seconds=RETRY_SECONDS)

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
            "id,created_at,cancelled_at,financial_status,shipping_lines,total_price,currency,line_items"
        ])
    }
    r = requests.get(url, headers=HEADERS, params=params, timeout=20)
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

def has_timetosser(order):
    """True if any line item's title/name contains the timetosser keyword."""
    for li in order.get("line_items", []):
        text = f"{li.get('title') or ''} {li.get('name') or ''}".lower()
        if TIMETOSSER_KEYWORD in text:
            return True
    return False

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
    eur_value = convert_to_eur(total_price - shipping_total, order.get("currency") or "EUR")
    specialorder = eur_value > (threshold_eur if threshold_eur is not None else magic_value)
    fastshipping = has_fast_shipping(order)

    if not sound_allowed() or not sound:
        return

    # a timetosser in the cart overrides the special/fast sounds
    if has_timetosser(order) and timetossersound:
        safe_playsound(TIMETOSSER_SOUND_FILENAME)
    elif fastshipping and fastsound:
        if specialorder and fastspecialsound:
            safe_playsound(FAST_SPECIAL_SHIPPING_FILENAME)
        else:
            safe_playsound(FAST_SHIPPING_FILENAME)
    elif specialorder and specialsound:
        safe_playsound(SPECIAL_SOUND_FILENAME)
    else:
        safe_playsound(SOUND_FILENAME)

while True:
    try:
        refresh_rates()
        refresh_threshold()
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