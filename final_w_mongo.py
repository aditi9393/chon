#python final.py --username USER --password PASS --drive A:\\drive\ --proxy --mongo-db cookies_db --mongo-col sessions 
# Uses selenium-wire so Proxy-Authorization is sent correctly for HTTP CONNECT.
# Adds --disable-quic and strict proxy mapping to avoid bypass quirks.
# Saves captured cookies to disk AND does a simple MongoDB insert.

import os
import sys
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

URL = "https://recruiter.foundit.sg/"

# Locators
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

NETWORK_ERROR_SNIPPETS = [
    "err_timed_out",
    "this site can’t be reached",
    "this site can't be reached",
    "dns_probe_finished",
    "check your internet connection",
    "connection timed out",
]

def is_network_error_page(driver) -> bool:
    try:
        txt = (driver.page_source or "").lower()
        return any(s in txt for s in NETWORK_ERROR_SNIPPETS)
    except Exception:
        return False

def find_first(driver, locators, timeout=10):
    last_exc = None
    for by, sel in locators:
        try:
            return WebDriverWait(driver, timeout).until(
                EC.presence_of_element_located((by, sel))
            )
        except Exception as e:
            last_exc = e
    if last_exc:
        raise last_exc
    raise NoSuchElementException("No locator matched")

def build_driver(proxy_url: str | None, *, headless: bool = False, fast: bool = False):
    chrome_opts = webdriver.ChromeOptions()
    chrome_opts.add_argument("--window-size=1366,900")
    chrome_opts.add_argument("--disable-quic")
    chrome_opts.add_argument(r"--proxy-bypass-list=<-loopback>;localhost;127.0.0.1")

    if headless:
        chrome_opts.add_argument("--headless=new")
        chrome_opts.add_argument("--disable-gpu")
    if fast:
        chrome_opts.page_load_strategy = "eager"
        chrome_opts.add_experimental_option("prefs", {
            "profile.managed_default_content_settings.images": 2,  # block images
            "profile.default_content_setting_values.notifications": 2,
        })
        chrome_opts.add_argument("--disable-extensions")
        chrome_opts.add_argument("--disable-infobars")

    seleniumwire_options = None
    if proxy_url:
        u = urlparse(proxy_url)
        if not u.scheme or not u.hostname or not u.port:
            raise ValueError(f"Invalid --proxy value: {proxy_url}")
        auth = f"{quote(u.username) if u.username else ''}:{quote(u.password) if u.password else ''}" if u.username else None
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
            'proxy': {
                'http': proxy_http,
                'https': proxy_http,
                'no_proxy': 'localhost,127.0.0.1'
            },
            'disable_capture': True,
            'mitm_http2': False,
            'suppress_connection_errors': True,
        }
        print(f"[DEBUG] Using proxy: {proxy_http}")

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=chrome_opts, seleniumwire_options=seleniumwire_options)
    driver.set_page_load_timeout(60)
    driver.set_script_timeout(60)
    return driver

def login_and_get_cookies(username: str, password: str, proxy: str | None,
                          allow_manual: bool = True, headless: bool = False, fast: bool = False):
    driver = build_driver(proxy, headless=headless, fast=fast)
    try:
        print(f"[DEBUG] Opening {URL}")
        driver.get(URL)
        time.sleep(2)
        if is_network_error_page(driver):
            print("[ERROR] Network error page (ERR_TIMED_OUT / unreachable). Check proxy/ISP and try again.")
            return [], None

        try:
            user_el = find_first(driver, USERNAME_LOCATORS, timeout=10)
            pass_el = find_first(driver, PASSWORD_LOCATORS, timeout=10)
            user_el.clear(); user_el.send_keys(username)
            pass_el.clear(); pass_el.send_keys(password)
            try:
                btn = find_first(driver, LOGIN_BTN_LOCATORS, timeout=5)
                btn.click()
            except Exception:
                pass_el.send_keys(Keys.ENTER)

            WebDriverWait(driver, 30).until(lambda d: len(d.get_cookies()) >= 1)
        except Exception as e:
            if allow_manual:
                print("[WARN] Login fields not found quickly. Proceeding to capture cookies from the landing session.")
            else:
                print(f"[ERROR] Login fields not found and --no-manual set. {e}")

        time.sleep(2)
        cookies = driver.get_cookies() or []
        print(f"[DEBUG] Captured {len(cookies)} cookies from {URL}")
        return cookies, driver.current_url
    finally:
        try:
            driver.quit()
        except Exception:
            pass

def save_to_drive_folder(cookies: list, drive_path: str):
    if not cookies:
        print("[ERROR] No cookies captured. Not saving.")
        return None
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    os.makedirs(drive_path, exist_ok=True)
    path = os.path.join(drive_path, f"cookies_{ts}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cookies, f, ensure_ascii=False, indent=2)
    print(f"[OK] Saved → {path}")
    return path

def save_to_mongo_simple(mongo_uri: str, db_name: str, col_name: str,
                         username: str, current_url: str | None, cookies: list):
    if not cookies:
        print("[ERROR] No cookies to save to Mongo.")
        return
    try:
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=4000)
        client.admin.command("ping")  # fail fast if not reachable
        doc = {
            "username": username,
            "source_url": URL,
            "current_url": current_url,
            "captured_at_utc": datetime.now(timezone.utc),
            "cookies": cookies,
        }
        res = client[db_name][col_name].insert_one(doc)
        print(f"[OK] Mongo saved _id={res.inserted_id} -> {db_name}.{col_name}")
    except mongo_errors.PyMongoError as e:
        print(f"[ERROR] Mongo save failed: {e}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--drive", default=r"A:\\drive")
    ap.add_argument("--no-manual", action="store_true", help="Disable manual fallback if fields not found")
    ap.add_argument("--headless", action="store_true", help="Run Chrome in headless mode (faster)")
    ap.add_argument("--fast", action="store_true", help="Performance tweaks: eager pageload + block images")
    #Mongo args
    ap.add_argument("--mongo-uri", default="mongodb://localhost:27017/")
    ap.add_argument("--mongo-db", default="cookies_db")
    ap.add_argument("--mongo-col", default="sessions")

    args = ap.parse_args()

    cookies, current_url = login_and_get_cookies(
        args.username,
        args.password,
        args.proxy,
        allow_manual=not args.no_manual,
        headless=args.headless,
        fast=args.fast,
    )

    save_to_drive_folder(cookies, drive_path=args.drive)
    save_to_mongo_simple(args.mongo_uri, args.mongo_db, args.mongo_col, args.username, current_url, cookies)
