import pandas as pd
from bs4 import BeautifulSoup


def convert_table_to_markdown(table):
    data = []
    rows = table.find_all('tr')

    if rows:
        num_cols = len(rows[0].find_all('td'))  # Xác định số cột tối đa
        for row in rows:
            cols = [ele.text.strip() for ele in row.find_all('td')]  # Lấy nội dung cột
            missing_cols = num_cols - len(cols)  # Số ô trống cần thêm
            cols = [""] * missing_cols + cols  # Thêm các ô trống vào bên trái
            data.append(cols)

    header = data[0] if data else []
    data = data[1:] if len(data) > 1 else data  # Loại bỏ header khỏi dữ liệu chính

    # Chuyển sang DataFrame
    df = pd.DataFrame(data, columns=header)
    # Save to markdown
    markdown_table = df.to_markdown(index=False, tablefmt="pipe")
    return markdown_table


