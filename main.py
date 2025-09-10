import asyncio
import json
import random
import logging
from playwright.async_api import async_playwright
import requests
from urllib.parse import urlparse


# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)


class AvitoAsyncParser:
    def __init__(self):
        # Данные прокси — подставишь свои
        self.proxy_host = "127.0.0.1"
        self.proxy_port = "8080"
        self.proxy_user = "username"
        self.proxy_pass = "password"

        # Прокси-строка для requests
        auth_part = f"{self.proxy_user}:{self.proxy_pass}@" if self.proxy_user and self.proxy_pass else ""
        self.proxies = {
            "http": f"http://{auth_part}{self.proxy_host}:{self.proxy_port}",
            "https": f"http://{auth_part}{self.proxy_host}:{self.proxy_port}",
        }

    async def init_browser(self):
        """Инициализация браузера через прокси"""
        logger.info("Запуск браузера через прокси...")
        playwright = await async_playwright().start()

        proxy_config = {
            "server": f"http://{self.proxy_host}:{self.proxy_port}"
        }
        if self.proxy_user and self.proxy_pass:
            proxy_config["username"] = self.proxy_user
            proxy_config["password"] = self.proxy_pass

        browser = await playwright.chromium.launch(
            headless=True,
            proxy=proxy_config,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
            ]
        )

        context = await browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            java_script_enabled=True
        )

        logger.info("Браузер успешно запущен")
        return browser, context, playwright

    async def extract_text(self, page, selector, default="Не указано"):
        """Извлечение текста из элемента"""
        try:
            element = await page.query_selector(selector)
            if element:
                text = await element.text_content()
                value = text.strip() if text else default
                logger.debug(f"Извлечено '{value}' по селектору {selector}")
                return value
        except Exception:
            logger.exception(f"Ошибка при извлечении текста по селектору {selector}")
        return default

    async def extract_images(self, page):
        """Извлечение ссылок на изображения"""
        images = []
        try:
            logger.info("Извлекаем изображения...")
            image_elements = await page.query_selector_all('img[itemprop="image"], img[data-marker*="image"]')
            for img in image_elements:
                src = await img.get_attribute('src')
                if src and not src.startswith('data:image') and src not in images:
                    images.append(src)
            logger.info(f"Найдено {len(images)} изображений")
        except Exception:
            logger.exception("Ошибка при извлечении изображений")
        return images

    async def parse_with_api_fallback(self, url):
        """Попытка парсинга через API"""
        logger.info("Пробуем получить данные через API Avito...")
        try:
            parsed_url = urlparse(url)
            path_parts = parsed_url.path.split('/')
            ad_id = path_parts[-1].split('_')[-1].split('?')[0]

            api_url = f"https://www.avito.ru/web/1/items/{ad_id}"
            logger.info(f"API запрос: {api_url}")

            headers = {
                "Accept": "application/json, text/plain, */*",
                "Referer": url
            }

            response = requests.get(api_url, headers=headers, proxies=self.proxies, timeout=10)
            logger.info(f"API ответ: {response.status_code}")

            if response.status_code == 200:
                data = response.json()
                logger.info("Успешно получили данные через API")

                result = {
                    "Район": data.get("location", {}).get("district", {}).get("name", "Не указано"),
                    "Адрес": data.get("location", {}).get("address", "Не указано"),
                    "Этаж": f"{data.get('floor', {}).get('value', 'Не указано')} из {data.get('floor', {}).get('total', '')}",
                    "Кол-во комнат": data.get("rooms", "Не указано"),
                    "Можно ли детей": "да" if data.get("childrenAllowed", False) else "нет",
                    "Можно ли животных": "да" if data.get("petsAllowed", False) else "нет",
                    "Можно ли курить": "да" if data.get("smokingAllowed", False) else "нет",
                    "Цена залога": f"{data.get('deposit', {}).get('value', 'Не указано')} {data.get('deposit', {}).get('currency', '₽')}",
                    "Цена в месяц": f"{data.get('price', {}).get('value', 'Не указано')} {data.get('price', {}).get('currency', '₽')} в месяц",
                    "Фотографии": [img.get("url") for img in data.get("images", []) if img.get("url")],
                    "Источник": "API"
                }
                return result
        except Exception:
            logger.exception("Ошибка при запросе к API")
        return None

    async def parse_page(self, url):
        logger.info(f"Начинаем парсинг страницы: {url}")

        api_result = await self.parse_with_api_fallback(url)
        if api_result:
            logger.info("Данные успешно получены через API")
            return api_result

        logger.info("API не сработало, пробуем парсить через браузер")
        browser, context, playwright = await self.init_browser()

        try:
            page = await context.new_page()
            await asyncio.sleep(random.uniform(1, 3))
            logger.info(f"Открываем страницу: {url}")

            await page.goto(url, timeout=60000, wait_until="domcontentloaded")

            try:
                await page.wait_for_selector('h1[itemprop="name"]', timeout=10000)
                logger.info("Страница загружена")
            except:
                logger.warning("Не удалось дождаться полного рендера страницы")

            title = await self.extract_text(page, 'h1[itemprop="name"]')
            price = await self.extract_text(page, 'span[itemprop="price"]')
            address_text = await self.extract_text(page, '[data-marker*="address"]')

            district = "Не указано"
            if address_text and ',' in address_text:
                district = address_text.split(',')[0].strip()

            params = {}
            logger.info("Парсим параметры...")
            for param in await page.query_selector_all('[data-marker*="params"] li, .item-params li, .params-paramsList li'):
                text = await param.text_content()
                if text and ':' in text:
                    key, value = text.split(':', 1)
                    params[key.strip()] = value.strip()
            logger.info(f"Найдено {len(params)} параметров")

            floor = params.get('Этаж', 'Не указано')
            rooms = params.get('Количество комнат', params.get('Комнаты', 'Не указано'))

            conditions = {}
            logger.info("Парсим условия...")
            for condition in await page.query_selector_all('[data-marker*="conditions"] li, .item-conditions li'):
                text = await condition.text_content()
                if text and ':' in text:
                    key, value = text.split(':', 1)
                    conditions[key.strip()] = value.strip()
            logger.info(f"Найдено {len(conditions)} условий")

            deposit = conditions.get('Залог', 'Не указано')

            rules = {}
            logger.info("Парсим правила...")
            for rule in await page.query_selector_all('[data-marker*="rules"] li, .item-rules li'):
                text = await rule.text_content()
                if text:
                    rules[text.strip()] = "да"
            logger.info(f"Найдено {len(rules)} правил")

            children_allowed = "да" if any("дети" in key.lower() for key in rules.keys()) else "нет"
            animals_allowed = "да" if any("животн" in key.lower() for key in rules.keys()) else "нет"
            smoking_allowed = "да" if any("курен" in key.lower() for key in rules.keys()) else "нет"

            images = await self.extract_images(page)

            result = {
                "Район": district,
                "Адрес": address_text,
                "Этаж": floor,
                "Кол-во комнат": rooms,
                "Можно ли детей": children_allowed,
                "Можно ли животных": animals_allowed,
                "Можно ли курить": smoking_allowed,
                "Цена залога": deposit,
                "Цена в месяц": price,
                "Фотографии": images,
                "Заголовок": title
            }

            logger.info("Парсинг страницы завершён успешно")
            return result
        except Exception:
            logger.exception(f"Ошибка при парсинге {url}")
            return None
        finally:
            await browser.close()
            await playwright.stop()
            logger.info("Браузер закрыт")


# Пример использования
async def main():
    parser = AvitoAsyncParser()
    url = "https://www.avito.ru/nizhniy_novgorod/kvartiry/4-k._kvartira_78_m_712_et._7599934578"
    result = await parser.parse_page(url)

    if result:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        logger.error("Не удалось распарсить страницу")


if __name__ == "__main__":
    asyncio.run(main())
