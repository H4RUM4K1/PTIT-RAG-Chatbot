from bs4 import BeautifulSoup
import requests
import time
import os
import random
from urllib.parse import urljoin, urlparse
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote

# compute repository-root data/crawled_data (fallback to Data/crawled_data)
REPO_ROOT = Path(__file__).resolve().parents[2]
PREFERRED = REPO_ROOT / "data" / "crawled_data"
FALLBACK = REPO_ROOT / "Data" / "crawled_data"
DEFAULT_DOWNLOAD_BASE = PREFERRED if PREFERRED.exists() or not FALLBACK.exists() else FALLBACK



def setup_session():
    session = requests.Session()
    retry_strategy = Retry(
        total=3,
        status_forcelist=[429, 500, 502, 503, 504],
        backoff_factor=1,
        respect_retry_after_header=True
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/90.0.4430.212 Safari/537.36",
        "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
                  "image/webp,*/*;q=0.8",
    })
    return session


def download_file(url, session, folder=None):
    # Determine base folder under repository if not provided
    if not folder:
        folder = str(Path(DEFAULT_DOWNLOAD_BASE) / "downloads")
    # map URL to hierarchical folder under `folder`
    def sanitize_segment_local(segment: str) -> str:
        seg = unquote(segment or "")
        seg = seg.strip()
        seg = unicodedata.normalize("NFKD", seg).encode("ascii", "ignore").decode("ascii")
        seg = re.sub(r"[\s/]+", "-", seg)
        seg = re.sub(r"[\\/:*?\"<>|%]", "-", seg)
        seg = re.sub(r"-+", "-", seg)
        seg = seg.strip("-_")
        return seg or "root"

    def url_to_dir_local(u: str, base_output: str) -> str:
        p = urlparse(u)
        netloc = p.netloc
        parts = [part for part in p.path.split("/") if part]
        sanitized = [sanitize_segment_local(part) for part in parts]
        path = Path(base_output) / netloc
        for s in sanitized:
            path = path / s
        return str(path)

    folder_path = url_to_dir_local(url, folder)
    os.makedirs(folder_path, exist_ok=True)
    basename = os.path.basename(urlparse(url).path) or "index"
    # sanitize filename
    basename = unquote(basename)
    basename = unicodedata.normalize("NFKD", basename).encode("ascii", "ignore").decode("ascii")
    basename = re.sub(r"[\\/:*?\"<>|%]", "-", basename)
    filename = os.path.join(folder_path, basename)
    try:
        print(f"Tải xuống: {url}")
        resp = session.get(url, timeout=15)  #KHÔNG còn verify=False
        resp.raise_for_status()
        with open(filename, "wb") as f:
            f.write(resp.content)
        print(f"Đã lưu {filename}")
    except Exception as e:
        print(f"Lỗi khi tải {url}: {e}")


def crawl_website(base_url, session, max_pages=100):
    visited = set()
    to_visit = [base_url]
    # Sử dụng base_url làm substring cho phép 
    allowed_substring = urlparse(base_url).netloc

    while to_visit and len(visited) < max_pages:
        url = to_visit.pop(0)
        if url in visited:
            continue
        visited.add(url)

        time.sleep(random.uniform(1, 3))

        try:
            print(f"Đang truy cập {url}")
            resp = session.get(url, timeout=15)  # ✅ KHÔNG còn verify=False
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "")

            # Nếu là file pdf/doc thì tải luôn
            if any(url.lower().endswith(ext) for ext in [".pdf", ".doc", ".docx", ".xls", ".xlsx"]):
                download_file(url, session)
                continue
            if "application/pdf" in content_type:
                download_file(url, session)
                continue

            # Nếu là trang HTML -> parse link
            if "text/html" in content_type:
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.find_all("a", href=True):
                    raw = a["href"].strip()
                    if not raw:
                        continue
                    # nếu có nhiều token trong href (kết hợp text/url), lấy token đầu tiên
                    if any(c.isspace() for c in raw):
                        raw = raw.split()[0]
                    # skip javascript/mailto/tel
                    if raw.startswith("javascript:") or raw.startswith("mailto:") or raw.startswith("tel:"):
                        continue
                    if raw.startswith("www."):
                        raw = "https://" + raw
                    try:
                        link = urljoin(url, raw)
                    except Exception:
                        continue
                    parsed = urlparse(link)
                    # only accept http(s) with a netloc
                    if parsed.scheme not in ("http", "https") or not parsed.netloc:
                        continue
                    # thêm link nếu netloc chứa substring của seed (bao gồm subdomains)
                    if allowed_substring in parsed.netloc:
                        if link not in visited and link not in to_visit:
                            to_visit.append(link)

        except Exception as e:
            print(f"Lỗi khi crawl {url}: {e}")

    print(f"Hoàn tất crawl {base_url}, đã thăm {len(visited)} trang.")


if __name__ == "__main__":
    session = setup_session()
    start_urls = [
        "https://ptit.edu.vn",
        "https://ptithcm.edu.vn"
    ]
    for url in start_urls:
        crawl_website(url, session, max_pages=300)
