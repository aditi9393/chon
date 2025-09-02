# Logs in
# Opens Search menu → Search (Search Form page)
# Clicks the big purple "Search" button
# Waits for POST .../edge/recruiter/v4/recruiter-srp/api/v1/search-v1
# Extracts EXACT Cookie header from that XHR
# Saves cookies_list + cookie_header + captured_request to Drive (JSON + .cookie.txt)
# Inserts same doc into Mongo

import os
import json
import time
import argparse
from datetime import datetime, timezone
from urllib.parse import urlparse, quote

from seleniumwire import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from webdriver_manager.chrome import ChromeDriverManager

from pymongo import MongoClient, errors as mongo_errors

BASE_URL = "https://recruiter.foundit.sg/"
SEARCH_V1_PATH = "/edge/recruiter/v4/recruiter-srp/api/v1/search-v1"

# -------------------- small helpers --------------------
NETWORK_ERROR_SNIPPETS = [
    "err_timed_out", "this site can’t be reached", "this site can't be reached",
    "dns_probe_finished", "check your internet connection", "connection timed out",
]

def _json_default(o):
    """Make json.dump work for datetimes and any odd objects."""
    if isinstance(o, datetime):
        return o.isoformat()
    try:
        return str(o)
    except Exception:
        return "<unserializable>"

def is_network_error_page(driver) -> bool:
    try:
        txt = (driver.page_source or "").lower()
        return any(s in txt for s in NETWORK_ERROR_SNIPPETS)
    except Exception:
        return False

def find_first(driver, locators, timeout=12):
    last_exc = None
    for by, sel in locators:
        try:
            return WebDriverWait(driver, timeout).until(EC.presence_of_element_located((by, sel)))
        except Exception as e:
            last_exc = e
    if last_exc:
        raise last_exc
    raise NoSuchElementException("No locator matched")

# -------------------- driver/proxy --------------------
def build_driver(proxy_url: str | None, *, headless: bool = False, fast: bool = False):
    chrome_opts = webdriver.ChromeOptions()
    chrome_opts.add_argument("--window-size=1366,900")
    chrome_opts.add_argument("--disable-quic")
    chrome_opts.add_argument("--disable-extensions")
    chrome_opts.add_argument("--disable-infobars")
    chrome_opts.add_argument("--disable-background-networking")
    chrome_opts.add_argument("--disable-features=UseChromeLocalCTPolicy,AutofillServerCommunication,OptimizationHints")
    chrome_opts.add_argument(r"--proxy-bypass-list=<-loopback>;localhost;127.0.0.1")
    if headless:
        chrome_opts.add_argument("--headless=new")
        chrome_opts.add_argument("--disable-gpu")
    if fast:
        chrome_opts.page_load_strategy = "eager"
        chrome_opts.add_experimental_option("prefs", {
            "profile.managed_default_content_settings.images": 2,
            "profile.default_content_setting_values.notifications": 2,
        })

    seleniumwire_options = {}
    if proxy_url:
        u = urlparse(proxy_url)
        if not u.scheme or not u.hostname or not u.port:
            raise ValueError(f"Invalid --proxy value: {proxy_url}")
        auth = None
        if u.username:
            user = quote(u.username)
            pwd = quote(u.password or "")
            auth = f"{user}:{pwd}"
        hostport = f"{u.hostname}:{u.port}"

        if u.scheme.startswith("socks"):
            proxy_http = f"{u.scheme}://{hostport}"
            if auth:
                proxy_http = f"{u.scheme}://{auth}@{hostport}"
        else:
            proxy_http = f"http://{hostport}"
            if auth:
                proxy_http = f"http://{auth}@{hostport}"

        seleniumwire_options = {
            'proxy': {'http': proxy_http, 'https': proxy_http, 'no_proxy': 'localhost,127.0.0.1'},
            'mitm_http2': False,
            'suppress_connection_errors': True,
        }
        print(f"[DEBUG] Using proxy: {proxy_http}")

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=chrome_opts, seleniumwire_options=seleniumwire_options)
    driver.set_page_load_timeout(60)
    driver.set_script_timeout(60)
    return driver

# -------------------- navigation --------------------
NAV_SEARCH_MENU = [
    (By.XPATH, "//span[normalize-space()='Search' and contains(@class,'menu')]"),
    (By.XPATH, "//a[contains(., 'Search') and contains(@class,'menu')]"),
    (By.XPATH, "//button[contains(., 'Search')]"),
]
NAV_SEARCH_ITEM = [
    (By.XPATH, "//div[contains(@role,'menu')]//a[normalize-space()='Search']"),
    (By.XPATH, "//a[normalize-space()='Search' and (contains(@href,'search') or contains(@href,'search-results'))]"),
]
SEARCH_BUTTON = [
    (By.XPATH, "//button[normalize-space()='Search']"),
    (By.CSS_SELECTOR, "button[type='button'].btn-primary"),
    (By.XPATH, "//button[contains(@class,'btn') and contains(.,'Search')]"),
]

def do_login(driver, username:str, password:str, allow_manual:bool=True):
    USERNAME_LOCATORS = [
        (By.ID, "login_username"),
        (By.NAME, "username"),
        (By.CSS_SELECTOR, "input[type=email]"),
        (By.CSS_SELECTOR, "input[name='email']"),
    ]
    PASSWORD_LOCATORS = [
        (By.ID, "login_password"),
        (By.NAME, "password"),
        (By.CSS_SELECTOR, "input[type=password]"),
    ]
    LOGIN_BTN_LOCATORS = [
        (By.ID, "login_button"),
        (By.CSS_SELECTOR, "button[type='submit']"),
        (By.CSS_SELECTOR, "button.login"),
        (By.XPATH, "//button[contains(., 'Log in') or contains(., 'Sign in')]"),
    ]

    driver.get(BASE_URL)
    time.sleep(2)
    if is_network_error_page(driver):
        raise RuntimeError("Network error page loaded")

    try:
        user_el = find_first(driver, USERNAME_LOCATORS, timeout=10)
        pass_el = find_first(driver, PASSWORD_LOCATORS, timeout=10)
        user_el.clear(); user_el.send_keys(username)
        pass_el.clear(); pass_el.send_keys(password)
        try:
            btn = find_first(driver, LOGIN_BTN_LOCATORS, timeout=4)
            btn.click()
        except Exception:
            pass_el.send_keys(Keys.ENTER)
        WebDriverWait(driver, 30).until(lambda d: len(d.get_cookies()) >= 1)
    except Exception:
        if not allow_manual:
            raise
        print("[WARN] Could not find login fields quickly; continuing (session may already be logged in).")

def go_to_search_form(driver):
    # Try menu → item
    try:
        m = find_first(driver, NAV_SEARCH_MENU, timeout=12)
        driver.execute_script("arguments[0].click();", m)
        time.sleep(0.5)
        item = find_first(driver, NAV_SEARCH_ITEM, timeout=6)
        driver.execute_script("arguments[0].click();", item)
    except Exception:
        print("[WARN] Search menu not clickable; trying direct URL to Search Form")
        driver.get("https://recruiter.foundit.sg/edge/recruiter/search-v1")

    # Wait briefly for the Search form page to settle
    try:
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.XPATH, "//button[contains(., 'Search')]"))
        )
    except TimeoutException:
        pass

def click_big_search(driver):
    try:
        btn = find_first(driver, SEARCH_BUTTON, timeout=10)
        driver.execute_script("arguments[0].click();", btn)
    except Exception:
        print("[WARN] Primary Search button not found; sending ENTER as fallback")
        driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ENTER)

def wait_and_capture_search_v1(driver, timeout=40):
    print("[DEBUG] Waiting for XHR →", SEARCH_V1_PATH)
    req = driver.wait_for_request(SEARCH_V1_PATH, timeout=timeout)

    cookie_hdr = ""
    try:
        cookie_hdr = req.headers.get("Cookie", "") or req.headers.get("cookie", "")
    except Exception:
        cookie_hdr = ""

    # Optional: capture small, useful subset for reproducing curl
    try:
        body = req.body
        if isinstance(body, (bytes, bytearray)):
            body = body.decode("utf-8", errors="replace")
    except Exception:
        body = None

    captured = {
        "url": req.url,
        "method": req.method,
        "headers_sample": {
            k: v for k, v in req.headers.items()
            if k.lower() in ["cookie", "content-type", "user-agent", "origin", "referer", "x-sitecontext", "x-channel-id", "x-subchannel-id"]
        },
        "body": body,
        "response_status": getattr(req.response, "status_code", None),
    }
    return cookie_hdr, captured

# -------------------- persistence --------------------
def save_to_drive_folder(data: dict, drive_path: str, basename: str):
    os.makedirs(drive_path, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    json_path = os.path.join(drive_path, f"{basename}_{ts}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=_json_default)
    print(f"[OK] Saved → {json_path}")

    if data.get("cookie_header"):
        txt_path = os.path.join(drive_path, f"{basename}_{ts}.cookie.txt")
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(data["cookie_header"])
        print(f"[OK] Saved cookie header → {txt_path}")

    return json_path

def save_to_mongo(mongo_uri: str, db_name: str, col_name: str, doc: dict):
    try:
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=4000)
        client.admin.command("ping")
        res = client[db_name][col_name].insert_one(doc)
        print(f"[OK] Mongo saved _id={res.inserted_id} -> {db_name}.{col_name}")
    except mongo_errors.PyMongoError as e:
        print(f"[ERROR] Mongo save failed: {e}")

# -------------------- main --------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--drive", default=r"A:\drive")
    ap.add_argument("--no-manual", action="store_true")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--mongo-uri", default="mongodb://localhost:27017/")
    ap.add_argument("--mongo-db", default="cookies_db")
    ap.add_argument("--mongo-col", default="sessions")
    args = ap.parse_args()

    driver = build_driver(args.proxy, headless=args.headless, fast=args.fast)
    try:
        do_login(driver, args.username, args.password, allow_manual=not args.no_manual)

        # snapshot of normal browser cookies
        time.sleep(1)
        cookies_list = driver.get_cookies() or []
        print(f"[DEBUG] baseline cookies: {len(cookies_list)}")

        # navigate and trigger the XHR
        go_to_search_form(driver)
        click_big_search(driver)

        # capture Cookie header from search-v1 XHR
        cookie_header, captured_request = wait_and_capture_search_v1(driver, timeout=40)
        if not cookie_header:
            print("[WARN] Could not read Cookie header from search-v1 request.")
        else:
            print(f"[OK] Captured search-v1 Cookie header ({len(cookie_header)} chars)")

        # assemble doc
        doc = {
            "username": args.username,
            "source_url": BASE_URL,
            "current_url": driver.current_url,
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "proxy_used": args.proxy or "",
            "cookies_list": cookies_list,
            "cookie_header": cookie_header,
            "captured_request": captured_request,
        }

        # save to Drive and Mongo
        save_to_drive_folder(doc, drive_path=args.drive, basename="foundit_search_v1")
        save_to_mongo(args.mongo_uri, args.mongo_db, args.mongo_col, doc)

    finally:
        try:
            driver.quit()
        except Exception:
            pass

if __name__ == "__main__":
    main()
