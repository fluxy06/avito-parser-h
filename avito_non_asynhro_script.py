from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from bs4 import BeautifulSoup
import re
import json

class AvitoParserSelenium:
    def __init__(self, url: str):
        self.url = url
        self.driver = self._init_driver()
        self.page_content = self._fetch_page()

    def _init_driver(self):
        chrome_options = Options()
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--disable-blink-features=AutomationControlled")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")

        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)
        return driver

    def _fetch_page(self):
        self.driver.get(self.url)
        try:
            WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located((By.TAG_NAME, "body"))
            )
        except Exception as e:
            print("Ошибка ожидания страницы:", e)
        html = self.driver.page_source
        return BeautifulSoup(html, "lxml")

    def parse_price(self):
        price_span = self.page_content.select_one("span#bx_item-price-value span[itemprop='price']")
        if price_span:
            price_text = price_span.get("content") or price_span.get_text(strip=True)
            period_span = self.page_content.select_one("span#bx_item-price-value span.JyWQn")
            period_text = period_span.get_text(strip=True) if period_span else ""
            return f"{price_text} ₽ {period_text}".strip()
        return None

    def parse_images(self):
        urls = []
        for img in self.page_content.select("img.desktop-1ky5g7j"):
            src = img.get("src")
            if src:
                urls.append(src)
        for span in self.page_content.select("span.yq7rU"):
            style = span.get("style", "")
            match = re.search(r'url\((.*?)\)', style)
            if match:
                urls.append(match.group(1))
        return urls

    def parse_section(self, title_text: str) -> dict:
        section = self.page_content.find("h2", string=lambda t: t and title_text in t)
        if not section:
            return {"error": f"Секция '{title_text}' не найдена"}
        container = section.find_parent()
        rows = container.find_all(["li", "div"])
        data = {}
        for row in rows:
            txt = row.get_text(" ", strip=True)
            if txt:
                if ":" in txt:
                    key, value = map(str.strip, txt.split(":", 1))
                    data[key] = value
        return data

    def parse_all(self):
        return {
            "О квартире": self.parse_section("О квартире"),
            "Условия": self.parse_section("Условия"),
            "Правила": self.parse_section("Правила"),
            "Цена": self.parse_price(),
            "Фотографии": self.parse_images(),
        }


if __name__ == "__main__":
    url = "https://www.avito.ru/cheboksary/kvartiry/2-k._kvartira_654_m_1323_et._1941922837?context=H4sIAAAAAAAA_wE_AMD_YToyOntzOjEzOiJsb2NhbFByaW9yaXR5IjtiOjE7czoxOiJ4IjtzOjE2OiI0V1E3RzJJSHlsWk9Rb25aIjt9LWd9Qj8AAAA"
    parser = AvitoParserSelenium(url)
    data = parser.parse_all()

    print(json.dumps(data, ensure_ascii=False, indent=4))
