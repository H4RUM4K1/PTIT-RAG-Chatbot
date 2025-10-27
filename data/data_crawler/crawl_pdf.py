import os
import requests
from bs4 import BeautifulSoup
import time
import urllib.parse
import argparse
from concurrent.futures import ThreadPoolExecutor
import logging
import re

# Thiết lập logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("pdf_downloader.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

def download_pdfs_from_url(url, output_folder, delay=1):
    """
    Tải xuống tất cả các file PDF từ thẻ div với ID khớp với mẫu regex

    Args:
        url: URL của trang web
        output_folder: Thư mục để lưu PDF
        div_pattern: Mẫu regex cho ID của div chứa các link PDF
        delay: Thời gian chờ giữa các lần tải (giây)

    Returns:
        Số lượng file PDF đã tải xuống thành công
    """
    # Tạo thư mục đầu ra nếu chưa tồn tại
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)
        logger.info(f"Đã tạo thư mục: {output_folder}")

    # Thiết lập headers để tránh bị chặn
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.5',
        'Connection': 'keep-alive',
        'Upgrade-Insecure-Requests': '1',
    }

    # Tải trang web
    logger.info(f"Đang tải trang web: {url}")
    try:
        # Thêm allow_redirects=True để xử lý chuyển hướng
        response = requests.get(url, headers=headers, timeout=15, verify=False, allow_redirects=True)
        response.raise_for_status()  # Kiểm tra lỗi HTTP
    except requests.exceptions.RequestException as e:
        logger.error(f"Lỗi khi tải trang web {url}: {e}")
        return 0

    # Parse HTML
    soup = BeautifulSoup(response.text, 'html.parser')

    # Debug: Lưu HTML để kiểm tra
    with open("debug_page.html", "w", encoding="utf-8") as f:
        f.write(response.text)
    logger.info(f"Đã lưu HTML vào debug_page.html để kiểm tra")

    # Khởi tạo danh sách để lưu tất cả các liên kết PDF
    all_pdf_links = []

    logger.info("Tìm kiếm PDF trong thẻ iframe...")
    iframe_tags = soup.find_all('iframe', src=True)
    for index, iframe in enumerate(iframe_tags, 1):
        src = iframe['src']
        logger.info(f"Tìm thấy iframe với src: {src}")

        # Kiểm tra xem src có phải là PDF không
        if '.pdf' in src.lower():
            # Tạo URL tuyệt đối nếu cần
            if not src.startswith('http'):
                base_url = '/'.join(url.split('/')[:3])  # Lấy domain từ URL gốc
                src = urllib.parse.urljoin(base_url, src)

            # Tìm tiêu đề nếu có
            title = None

            # Cố gắng tìm tiêu đề từ thẻ div có class="tieude" gần nhất
            parent = iframe.parent
            while parent and title is None:
                tieude_div = parent.find_previous('div', class_='tieude')
                if tieude_div:
                    a_tag = tieude_div.find('a')
                    if a_tag and a_tag.get_text().strip():
                        title = a_tag.get_text().strip()
                        break
                # Di chuyển lên một cấp
                if parent.parent:
                    parent = parent.parent
                else:
                    break

            # Nếu không tìm được tiêu đề, sử dụng tên file
            if not title:
                title = os.path.basename(src)

            logger.info(f"Tìm thấy PDF trong iframe: {title} - {src}")
            all_pdf_links.append((src, title, "iframe"))

    # Đếm số lượng file đã tải thành công
    success_count = 0

    # Phan tich input url
    prefix = url.strip(".html").split("vn/")[-1]
    prefix = prefix.replace("-", "_")

    # Tải xuống từng file PDF
    for i, (url, title, _) in enumerate(all_pdf_links):
        file_name = title.replace(" ", "_") + ".pdf"
        file_path = os.path.join(output_folder, prefix + "/" + file_name)

        # Kiểm tra xem file đã tồn tại chưa
        if os.path.exists(file_path):
            logger.info(f"[{i+1}/{len(all_pdf_links)}] File đã tồn tại: {file_name}")
            success_count += 1
            continue
        else:
            os.makedirs(os.path.dirname(file_path), exist_ok=True)

        # Tải file PDF
        try:
            logger.info(f"[{i+1}/{len(all_pdf_links)}] Đang tải {url}")
            pdf_response = requests.get(url, headers=headers, timeout=30, verify=False, allow_redirects=True)

            # Kiểm tra Content-Type
            content_type = pdf_response.headers.get('Content-Type', '').lower()
            # Kiểm tra nếu là PDF hoặc application/octet-stream hoặc URL có đuôi .pdf
            if 'application/pdf' in content_type or 'application/octet-stream' in content_type or url.lower().endswith(
                    '.pdf'):
                # Lưu file
                with open(file_path, 'wb') as f:
                    f.write(pdf_response.content)

                    logger.info(f"[{i+1}/{len(all_pdf_links)}] Đã tải xuống: {file_name}")
                    success_count += 1
            else:
                logger.warning(f"[{i}/{len(all_pdf_links)}] Không phải PDF: {url} (Content-Type: {content_type})")

            # Đợi một chút để tránh tải quá nhanh
            time.sleep(delay)
        except Exception as e:
            logger.error(f"[{i}/{len(all_pdf_links)}] Lỗi khi tải {url}: {e}")
    logger.info(f"Hoàn thành trang {url}! Đã tải {success_count}/{len(all_pdf_links)} file PDF vào {output_folder}")
    return success_count

def download_list(urls, output_folder,delay=1):
    total_pdfs = 0
    with ThreadPoolExecutor(max_workers=3) as executor:
        # Tạo các futures cho mỗi URL
        futures = {executor.submit(download_pdfs_from_url, url, output_folder, delay): url for url
                   in urls}

        # Xử lý kết quả khi hoàn thành
        for future in futures:
            url = futures[future]
            try:
                pdfs_count = future.result()
                total_pdfs += pdfs_count
            except Exception as e:
                logger.error(f"Lỗi không xác định khi xử lý {url}: {e}")

    logger.info(f"Tổng cộng đã tải xuống {total_pdfs} file PDF từ {len(urls)} trang web")

def read_urls_from_file(file_path):
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            urls = [line.strip() for line in f if line.strip() and not line.strip().startswith('#')]
        logger.info(f"Đã đọc {len(urls)} URL từ file {file_path}")
        return urls
    except Exception as e:
        logger.error(f"Lỗi khi đọc file URL {file_path}: {e}")
        return []


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('-u','--url', help="URL của trang web cần tải PDF")
    group.add_argument('-o', '--output', help="Output folder, mặc định là ../data/pdf", default="../data/pdf")
    group.add_argument('-f', '--file', help='File chứa danh sách URL (mỗi URL một dòng)')
    group.add_argument('-l', '--urls', nargs='+', help='Danh sách các URL cách nhau bởi khoảng trắng')

    args = parser.parse_args()

    urls = []
    if args.url:
        urls = [args.url]
    elif args.urls:
        urls = args.urls
    elif args.file:
        urls = read_urls_from_file(args.file)

    if not urls:
        logger.error("Không có URL nào để xử lý.")
        return

    # Xử lý các URL
    download_list(urls, args.output, delay=1)


if __name__ == '__main__':
    main()
