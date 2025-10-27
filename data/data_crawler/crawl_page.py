import argparse
import json
import logging
import sys
import io
import unicodedata
from urllib.parse import unquote
import time
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Set
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup, NavigableString, Tag
import requests
import re
from requests.packages.urllib3.exceptions import InsecureRequestWarning

# Suppress SSL warnings
requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

# Logging config: File + UTF-8 console (wrap stdout to avoid encoding errors)
stream_handler = logging.StreamHandler(io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace"))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.FileHandler("crawler.log"), stream_handler],
)
logger = logging.getLogger("web_crawler")

DEFAULT_CONFIG = {
    "headers": {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/91.0.4472.124 Safari/537.36"
    },
    "request_timeout": 30,
    "rate_limit_delay": 1.0,
    "output_dir": "crawled_data",
}

# Make output directory under repository root data/crawled_data (fallback to Data/crawled_data)
REPO_ROOT = Path(__file__).resolve().parents[2]
preferred = REPO_ROOT / "data" / "crawled_data"
fallback = REPO_ROOT / "Data" / "crawled_data"
DEFAULT_CONFIG["output_dir"] = str(preferred if preferred.exists() or not fallback.exists() else fallback)



def sanitize_filename(url: str) -> str:
    parsed = urlparse(url)
    safe_name = parsed.netloc + parsed.path
    # Decode percent-encodings
    safe_name = unquote(safe_name)
    # Loại bỏ khoảng trắng dư và normalize unicode -> ascii
    safe_name = safe_name.strip("/")
    # Replace path separators
    safe_name = safe_name.replace("/", "_").replace("\\", "_")
    # Normalize unicode and drop non-ascii (Vietnamese chars -> removed)
    safe_name = unicodedata.normalize("NFKD", safe_name).encode("ascii", "ignore").decode("ascii")
    # Replace any remaining whitespace with underscore
    safe_name = re.sub(r"\s+", "_", safe_name)
    # Remove chars invalid on Windows filenames
    safe_name = re.sub(r"[\\/:*?\"<>|%]", "_", safe_name)
    # Collapse multiple underscores
    safe_name = re.sub(r"_+", "_", safe_name)
    # Trim to a safe length (avoid very long paths)
    max_len = 200
    if len(safe_name) > max_len:
        safe_name = safe_name[:max_len]
    safe_name = safe_name.strip("_")
    return safe_name if safe_name else parsed.netloc


def sanitize_segment(segment: str) -> str:
    """Sanitize a single path segment to a safe folder name.

    Replaces spaces with '-', removes/normalizes unicode, and strips
    filesystem-invalid characters.
    """
    from urllib.parse import unquote
    import unicodedata

    seg = unquote(segment)
    seg = seg.strip()
    seg = unicodedata.normalize("NFKD", seg).encode("ascii", "ignore").decode("ascii")
    # replace whitespace and slashes with hyphen
    seg = re.sub(r"[\s/]+", "-", seg)
    # remove invalid chars
    seg = re.sub(r"[\\/:*?\"<>|%]", "-", seg)
    seg = re.sub(r"-+", "-", seg)
    seg = seg.strip("-_")
    # fallback
    return seg or "root"


def url_to_dir(url: str, base_output: str) -> Path:
    """Convert URL into hierarchical directory under base_output.

    Example: https://daotao.ptit.edu.vn/chuong-trinh-dao-tao/cntt ->
    <base_output>/daotao.ptit.edu.vn/chuong-trinh-dao-tao/cntt
    """
    parsed = urlparse(url)
    netloc = parsed.netloc
    parts = [p for p in parsed.path.split("/") if p]
    sanitized = [sanitize_segment(p) for p in parts]
    dir_path = Path(base_output) / netloc
    for seg in sanitized:
        dir_path = dir_path / seg
    return dir_path


def fetch_page(url: str, config: Dict) -> Optional[BeautifulSoup]:
    try:
        logger.info(f"Fetching URL: {url}")
        response = requests.get(
            url,
            headers=config["headers"],
            verify=False,
            timeout=config["request_timeout"],
        )
        response.raise_for_status()
        return BeautifulSoup(response.text, "html.parser")
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to fetch {url}: {e}")
        return None


def clean_html(soup: BeautifulSoup) -> BeautifulSoup:
    selectors = [
        "footer", "nav", "script", "style",
        ".sidebar", ".ads", ".advertisement", ".breadcrumbs"
    ]
    for sel in selectors:
        for el in soup.select(sel):
            el.decompose()
    return soup


def extract_content(soup: BeautifulSoup) -> List[str]:
    markdown = []
    unique_content = set()

    for element in soup.find_all(["h1", "h2", "h3", "p", "ul", "ol"]):
        text = element.get_text(strip=True)
        if not text or text in unique_content:
            continue
        if element.name.startswith("h"):
            level = int(element.name[1])
            markdown.append(f"{'#' * level} {text}")
        elif element.name == "p":
            markdown.append(text)
        elif element.name == "ul":
            for li in element.find_all("li", recursive=False):
                markdown.append(f"- {li.get_text(strip=True)}")
        elif element.name == "ol":
            for i, li in enumerate(element.find_all("li", recursive=False), 1):
                markdown.append(f"{i}. {li.get_text(strip=True)}")
        unique_content.add(text)
    return markdown


def save_content(content: List[str], output_file: str) -> None:
    try:
        with open(output_file, "w", encoding="utf-8") as f:
            f.write("\n\n".join(content))
        logger.info(f"Content saved to {output_file}")
    except IOError as e:
        logger.error(f"Failed to save {output_file}: {e}")


def save_metadata(url: str, title: str, content_file: str, metadata_file: str):
    metadata = {
        "url": url,
        "title": title,
        "crawl_date": datetime.now().isoformat(),
        "content_file": content_file,
    }
    try:
        with open(metadata_file, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
        logger.info(f"Metadata saved to {metadata_file}")
    except IOError as e:
        logger.error(f"Failed to save metadata: {e}")


def crawl_url(url: str, config: Dict) -> bool:
    soup = fetch_page(url, config)
    if not soup:
        return False

    title = soup.title.string.strip() if soup.title else "Untitled"
    # tạo thư mục phân cấp theo netloc và các segment của path
    out_dir = url_to_dir(url, config["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)

    soup = clean_html(soup)
    content = extract_content(soup)
    if not content:
        return False

    content_file = out_dir / "content.md"
    save_content(content, str(content_file))
    metadata_file = out_dir / "metadata.json"
    save_metadata(url, title, str(content_file), str(metadata_file))
    return True


def get_internal_links(soup: BeautifulSoup, base_url: str, allowed_netloc: str) -> Set[str]:
    """
    Lấy các link nội bộ nhưng dùng `allowed_netloc` (derived from seed/start_url)
    để chấp nhận subdomains. Điều này tránh việc giới hạn bởi netloc của trang hiện tại.

    Args:
        soup: BeautifulSoup của trang hiện tại
        base_url: URL hiện tại (dùng để resolve relative links)
        allowed_netloc: netloc của seed (ví dụ 'ptit.edu.vn')
    """
    links = set()
    for a in soup.find_all("a", href=True):
        raw = a["href"].strip()
        if not raw:
            continue
        # Nếu có nhiều token (ví dụ chứa cả text và url), lấy token đầu tiên
        if any(c.isspace() for c in raw):
            raw = raw.split()[0]

        # Bỏ qua các schema không HTTP
        if raw.startswith("javascript:") or raw.startswith("mailto:") or raw.startswith("tel:"):
            continue

        # Sửa các trường hợp 'www.example.com' thành 'https://www.example.com'
        if raw.startswith("www."):
            raw = "https://" + raw

        # Một số href có dạng '//domain/path' - urljoin sẽ xử lý nhưng giữ nguyên
        try:
            href = urljoin(base_url, raw)
        except Exception:
            continue

        parsed = urlparse(href)
        # chỉ chấp nhận http/https có netloc
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            continue

        # cho phép crawl nếu netloc chứa allowed_netloc (seed)
        if allowed_netloc in parsed.netloc:
            links.add(href.split("#")[0])  # bỏ fragment
    return links


def crawl_domain(start_url: str, config: Dict, max_pages: int = 10000):
    visited = set()
    queue = [start_url]
    # Lấy allowed_netloc từ start_url để dùng làm substring match cho toàn bộ domain
    allowed_netloc = urlparse(start_url).netloc

    while queue and len(visited) < max_pages:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)

        soup = fetch_page(url, config)
        if not soup:
            continue

        # Crawl và lưu — bọc try/except để không dừng toàn bộ crawl khi có lỗi
        try:
            crawl_url(url, config)
        except Exception as e:
            logger.error(f"Error crawling/saving {url}: {e}", exc_info=True)

        # Lấy link nội bộ (dùng allowed_netloc của seed để chấp nhận subdomains)
        try:
            new_links = get_internal_links(soup, url, allowed_netloc)
            for link in new_links:
                # tránh thêm link đã thăm hoặc đã nằm trong queue
                if link not in visited and link not in queue:
                    queue.append(link)
        except Exception as e:
            logger.error(f"Error extracting links from {url}: {e}", exc_info=True)

        time.sleep(config["rate_limit_delay"])


def main():
    config = DEFAULT_CONFIG.copy()

    domains = [
        "https://ptit.edu.vn/",
        "https://ptithcm.edu.vn/",
    ]

    for domain in domains:
        crawl_domain(domain, config, max_pages=30)  # Giới hạn 30 page mỗi domain


if __name__ == "__main__":
    main()
