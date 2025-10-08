import json
import os
from datetime import datetime
from time import sleep

import requests
from dateutil import parser
from playsound import playsound
from woocommerce import API


SOUND_FILENAME = "sound.wav"
SPECIAL_SOUND_FILENAME = "special_sound.wav"
FAST_SHIPPING_FILENAME = "fast_sound.wav"
FAST_SPECIAL_SHIPPING_FILENAME = "fast_special_sound.wav"


sound = None
specialsound = None
fastsound = None
fastspecialsound = None

# sound settings
# 24 hour notation
no_sound_before = 11
no_sound_after = 18

# if the order total (excl. shipping) is greater than this value,
# play the special sound
magic_value = 250

# change working directory to this folder
os.chdir(os.path.dirname(os.path.abspath(__file__)))


# check if sound.wav exists
try:
    open(SOUND_FILENAME, "r")
    sound = True
except IOError:
    print("Audio file not found")
    sound = None

# check if special_sound.wav exists
try:
    open(SPECIAL_SOUND_FILENAME, "r")
    specialsound = True
except IOError:
    print("Special audio file not found")
    specialsound = None

try:
    open(FAST_SHIPPING_FILENAME, "r")
    fastsound = True
except IOError:
    print("Fast shipping audio file not found")
    fastsound = None

try:
    open(FAST_SPECIAL_SHIPPING_FILENAME, "r")
    fastspecialsound = True
except IOError:
    print("Fast special shipping audio file not found")
    fastspecialsound = None

# get secret keys from file
with open("keys.json") as f:
    keys = json.load(f)

PLATFORM_STATUS_MAPPING = {
    "woocommerce": {"processing"},
    "shopify": {"paid", "authorized"},
}


def fetch_latest_order_woocommerce(config):
    wcapi = API(
        url=config["url"],
        consumer_key=config["consumer_key"],
        consumer_secret=config["consumer_secret"],
        version="wc/v3",
    )

    orders = wcapi.get("orders").json()
    if not orders:
        raise ValueError("No orders returned from WooCommerce")

    order = orders[0]
    shipping_lines = order.get("shipping_lines", [])
    shipping_method = (
        shipping_lines[0].get("method_title") if shipping_lines else None
    )

    return {
        "timestamp": order["date_created"],
        "status": order.get("status", ""),
        "total": order.get("total", "0"),
        "shipping_total": order.get("shipping_total", "0"),
        "shipping_method": shipping_method,
    }


def fetch_latest_order_shopify(config):
    store_domain = config["shopify_store_domain"]
    access_token = config["shopify_access_token"]

    endpoint = f"https://{store_domain}/admin/api/2023-07/orders.json"
    params = {"status": "any", "limit": 1, "order": "created_at desc"}
    headers = {"X-Shopify-Access-Token": access_token}

    response = requests.get(endpoint, headers=headers, params=params, timeout=10)
    response.raise_for_status()

    data = response.json()
    orders = data.get("orders", [])
    if not orders:
        raise ValueError("No orders returned from Shopify")

    order = orders[0]
    shipping_lines = order.get("shipping_lines", [])
    shipping_total_value = sum(
        float(line.get("price", 0) or 0) for line in shipping_lines
    )
    shipping_method = shipping_lines[0].get("title") if shipping_lines else None

    return {
        "timestamp": order["created_at"],
        "status": order.get("financial_status", ""),
        "total": order.get("total_price", "0"),
        "shipping_total": f"{shipping_total_value:.2f}",
        "shipping_method": shipping_method,
    }


def fetch_latest_order(platform, config):
    if platform == "woocommerce":
        return fetch_latest_order_woocommerce(config)
    if platform == "shopify":
        return fetch_latest_order_shopify(config)
    raise ValueError(f"Unsupported platform '{platform}'")


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


platform = keys.get("platform", "woocommerce").lower()
if platform not in PLATFORM_STATUS_MAPPING:
    raise ValueError(
        "Unsupported platform configured in keys.json: {platform}".format(
            platform=platform
        )
    )

print("Started, checking for new orders...")


while True:
    try:
        # create file if it doesn't exist
        with open("last_order.txt", "a+") as f:
            pass

        latest_order = fetch_latest_order(platform, keys)
        latest_order_str = latest_order["timestamp"]
        latest_order_time = parser.parse(latest_order_str)
        shipping_method = latest_order.get("shipping_method") or ""
        fastshipping = "free" not in shipping_method.lower()

        # read previous last order
        with open("last_order.txt", "r") as f:
            prev_last_order_str = f.read()
            try:
                if (
                    parser.parse(prev_last_order_str) < latest_order_time
                    and latest_order["status"].lower()
                    in PLATFORM_STATUS_MAPPING[platform]
                ):
                    print("new order!!!")
                    total_value = to_float(latest_order["total"])
                    shipping_total_value = to_float(latest_order["shipping_total"])
                    specialorder = total_value - shipping_total_value > magic_value
                    if sound and no_sound_before <= datetime.now().hour < no_sound_after:
                        if fastshipping and fastsound:
                            if specialorder and fastspecialsound:
                                playsound(FAST_SPECIAL_SHIPPING_FILENAME)
                            else:
                                playsound(FAST_SHIPPING_FILENAME)
                        elif specialorder and specialsound:
                            playsound(SPECIAL_SOUND_FILENAME)
                        else:
                            playsound(SOUND_FILENAME)
                    # write new last order
                    with open("last_order.txt", "w") as f:
                        f.write(latest_order_str)
                # else:
                #     print('no new order....')
                #     print('yet!')
            except ValueError as e:
                print("no valid previous order found")
                with open("last_order.txt", "w") as f:
                    f.write(latest_order_str)
    except Exception as e:
        print(e)
        print("error, trying again in 5 seconds...")
    sleep(5)
