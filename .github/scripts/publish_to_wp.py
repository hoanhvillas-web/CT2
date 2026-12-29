import os
import re
import glob
import json
import requests
from urllib.parse import urljoin

WP_URL = os.environ["WP_URL"].rstrip("/")
WP_USER = os.environ["WP_USER"]
WP_APP_PASS = os.environ["WP_APP_PASS"]
POST_STATUS = os.environ.get("WP_POST_STATUS", "publish")
AUTH = (WP_USER, WP_APP_PASS)
HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 (compatible; HoanhVillasBot/1.0)"
}


def extract_meta(html_path):
    html = open(html_path, encoding="utf-8").read()
    # Title from <h1 ...> or <title>
    m_h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S | re.I)
    title = re.sub(r"<[^>]+>", "", m_h1.group(1)).strip() if m_h1 else os.path.basename(html_path)
    # Content inside <article> or <main> or <body>
    m_art = re.search(r"<article[^>]*>(.*?)</article>", html, re.S | re.I)
    m_main = re.search(r"<main[^>]*>(.*?)</main>", html, re.S | re.I)
    if m_art:
        body = m_art.group(1)
    elif m_main:
        body = m_main.group(1)
    else:
        m_body = re.search(r"<body[^>]*>(.*?)</body>", html, re.S | re.I)
        body = m_body.group(1) if m_body else html

    slug = os.path.splitext(os.path.basename(html_path))[0].lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-")
    return title, slug, body


def get_or_create_category(cat_name):
    if not cat_name:
        return None
    r = requests.get(f"{WP_URL}/wp-json/wp/v2/categories", params={"search": cat_name}, auth=AUTH, headers=HEADERS)
    r.raise_for_status()
    for c in r.json():
        if c["name"].strip().lower() == cat_name.strip().lower():
            return c["id"]
    # Create new category
    r2 = requests.post(
        f"{WP_URL}/wp-json/wp/v2/categories",
        auth=AUTH,
        headers=HEADERS,
        json={"name": cat_name.strip()},
    )
    r2.raise_for_status()
    if r.status_code != 200:
    print(f"[DEBUG {r.status_code}] {r.text[:500]}")
    return r2.json()["id"]


def upsert_post(endpoint, title, slug, body, category_ids=None):
    # Check if already exists by slug
    r = requests.get(f"{WP_URL}/wp-json/wp/v2/{endpoint}", params={"slug": slug, "status": "any"}, auth=AUTH, headers=HEADERS)
    r.raise_for_status()
    existing = r.json()

    payload = {
        "title": title,
        "slug": slug,
        "content": body,
        "status": POST_STATUS,
    }
    if category_ids and endpoint == "posts":
        payload["categories"] = category_ids

    if existing:
        post_id = existing[0]["id"]
        res = requests.post(f"{WP_URL}/wp-json/wp/v2/{endpoint}/{post_id}", auth=AUTH, headers=HEADERS, json=payload)
        action = "UPDATED"
    else:
        res = requests.post(f"{WP_URL}/wp-json/wp/v2/{endpoint}", auth=AUTH, headers=HEADERS, json=payload)
        action = "CREATED"

    res.raise_for_status()
    data = res.json()
    print(f"[{action}] {endpoint} | ID={data['id']} | {title} | {data.get('link')}")
    return data


def add_to_menu(menu_name, item_title, object_id, url):
    # Note: WordPress REST API core only supports menus if WP 5.9+ Menu API or plugin is enabled.
    try:
        rm = requests.get(f"{WP_URL}/wp-json/wp/v2/menus", auth=AUTH)
        if rm.status_code != 200:
            print(f"[INFO] Menu API không bật sẵn (HTTP {rm.status_code}). Bạn chỉ cần kéo trang vào menu '{menu_name}' 1 lần trong Appearance -> Menus.")
            return
        menus = rm.json()
        target_menu = next((m for m in menus if m["name"].strip().lower() == menu_name.strip().lower()), None)
        if not target_menu:
            print(f"[INFO] Chưa tìm thấy menu tên '{menu_name}'.")
            return
        requests.post(
            f"{WP_URL}/wp-json/wp/v2/menu-items",
            auth=AUTH,
            headers=HEADERS,
            json={
                "title": item_title,
                "url": url,
                "menus": target_menu["id"],
                "object": "page",
                "object_id": object_id,
                "type": "post_type",
                "status": "publish",
            },
        )
        print(f"[MENU] Đã thêm '{item_title}' vào menu '{menu_name}'.")
    except Exception as e:
        print(f"[INFO] Bỏ qua thêm menu tự động: {e}")


def main():
    # 1. Process pages/*.html (Dự án chính -> Trang + thêm vào menu "Đang mở bán")
    for p in sorted(glob.glob("pages/**/*.html", recursive=True)):
        title, slug, body = extract_meta(p)
        data = upsert_post("pages", title, slug, body)
        add_to_menu("Đang mở bán", title, data["id"], data.get("link", ""))

    # 2. Process posts/<ten-du-an>/*.html (Bài vệ tinh -> tự tạo & gắn Category theo tên thư mục)
    for p in sorted(glob.glob("posts/**/*.html", recursive=True)):
        rel = os.path.relpath(p, "posts")
        parts = rel.split(os.sep)
        cat_name = parts[0].replace("-", " ").title() if len(parts) > 1 else "Dự án"
        cat_id = get_or_create_category(cat_name)
        title, slug, body = extract_meta(p)
        upsert_post("posts", title, slug, body, category_ids=[cat_id] if cat_id else None)


if __name__ == "__main__":
    main()
