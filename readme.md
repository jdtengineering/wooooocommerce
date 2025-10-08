# Wooooocommerce

Play a sound everytime someone bought something on your WooCommerce or Shopify shop, woooooo! (That's 5 o's)

How to use:
Create the appropriate API credentials for your platform and add them to a file called `keys.json`.

Every time the script runs, it fetches the most recent order and checks for new WooCommerce `processing` orders or Shopify orders that are `paid`/`authorized`. If that timestamp is newer than the previous last date, it must be a new order!

### Requirements
- Python 3
- pip
- virtualenv (not strictly needed)

### Installation
```
virtualenv venv
venv\Scripts\activate
pip install -r requirements
```

### Configuring WooCommerce
Go to WooCommerce settings > Advanced

![add rest api key](https://github.com/user-attachments/assets/e8c5b0c5-03bf-414d-996a-50e3ee4b5e54)

Create new keys

![key details](https://user-images.githubusercontent.com/8831830/195899932-f1840d55-948b-4bca-b849-679b9c708f8a.png)

Copy these keys to `keys.json`. Don't share these with anyone else!

![new details](https://user-images.githubusercontent.com/8831830/195899945-92a6b997-8f0d-4c9f-be49-fdff5979d959.png)

### Configuring Shopify

Create a private app or custom app in the Shopify admin with access to read orders. Grab the store domain (for example `your-store.myshopify.com`) and Admin API access token, and add them to `keys.json`.

### Using
Update `keys.json` with your credentials and desired platform:

```
{
    "platform": "woocommerce",  # or "shopify"
    "url": "https://example.com",
    "consumer_key": "your_key",
    "consumer_secret": "your_secret",
    "shopify_store_domain": "your-store.myshopify.com",
    "shopify_access_token": "your_shopify_access_token"
}
```

For WooCommerce shops set `platform` to `woocommerce` and fill in the URL and REST API keys. For Shopify shops set `platform` to `shopify` and provide the store domain and Admin API access token. Unused fields can remain with placeholder values.

Then run the script by:
```
venv\Scripts\activate
python wooooocommerce.py
```

### How to install as service on Ubuntu Linux
Copy `wooooocommerce.service` to `/etc/systemd/system/`

Edit the file and replace USERNAME with your Linux username

Type this into your terminal to enable the systemd service

```
sudo systemd daemon-reload
sudo systemctl start wooooocommerce.service
```
