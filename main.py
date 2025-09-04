import asyncio
import json
import random
from playwright.async_api import async_playwright
import requests
from urllib.parse import urlparse


class AvitoAsyncParser:
    def __init__(self):
        self.user_agents = [
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:89.0) Gecko/20100101 Firefox/89.0",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/14.1.1 Safari/605.1.15"
        ]

    async def init_browser(self):
        """Инициализация браузера"""
        playwright = await async_playwright().start()

        user_agent = random.choice(self.user_agents)

        browser = await playwright.chromium.launch(
            headless=True,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
            ]
        )

        context = await browser.new_context(
            user_agent=user_agent,
            viewport={'width': 1920, 'height': 1080},
            java_script_enabled=True
        )

        return browser, context, playwright

    async def extract_text(self, page, selector, default="Не указано"):
        """Извлечение текста из элемента"""
        try:
            element = await page.query_selector(selector)
            if element:
                text = await element.text_content()
                return text.strip() if text else default
        except:
            pass
        return default

    async def extract_images(self, page):
        """Извлечение ссылок на изображения"""
        images = []
        try:
            image_elements = await page.query_selector_all('img[itemprop="image"], img[data-marker*="image"]')
            for img in image_elements:
                src = await img.get_attribute('src')
                if src and not src.startswith('data:image') and src not in images:
                    images.append(src)
        except:
            pass
        return images

    async def parse_with_api_fallback(self, url):
        """Попытка парсинга через API как запасной вариант"""
        try:
            # Извлекаем ID объявления из URL
            parsed_url = urlparse(url)
            path_parts = parsed_url.path.split('/')
            ad_id = path_parts[-1].split('_')[-1].split('?')[0]

            # Формируем URL API Avito
            api_url = f"https://www.avito.ru/web/1/items/{ad_id}"

            # Делаем запрос к API
            headers = {
                "User-Agent": random.choice(self.user_agents),
                "Accept": "application/json, text/plain, */*",
                "Referer": url
            }

            response = requests.get(api_url, headers=headers, timeout=10)
            if response.status_code == 200:
                data = response.json()

                # Извлекаем данные из JSON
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
        except Exception as e:
            print(f"Ошибка при запросе к API: {e}")

        return None

    async def parse_page(self, url):
        """Основной метод парсинга страницы"""
        # Сначала пробуем получить данные через API
        api_result = await self.parse_with_api_fallback(url)
        if api_result:
            print("Данные получены через API")
            return api_result

        # Если API не сработало, используем браузер
        browser, context, playwright = await self.init_browser()

        try:
            page = await context.new_page()

            # Добавляем случайную задержку перед запросом
            await asyncio.sleep(random.uniform(1, 3))

            # Переходим на страницу
            await page.goto(url, timeout=60000, wait_until="domcontentloaded")

            # Ждем загрузки основных элементов
            try:
                await page.wait_for_selector('h1[itemprop="name"]', timeout=10000)
            except:
                print("Не удалось дождаться загрузки страницы. Пробуем извлечь данные...")

            # Парсим основные данные
            title = await self.extract_text(page, 'h1[itemprop="name"]')
            price = await self.extract_text(page, 'span[itemprop="price"]')

            # Парсим адрес и район
            address_text = await self.extract_text(page, '[data-marker*="address"]')

            # Извлекаем район из адреса
            district = "Не указано"
            if address_text and ',' in address_text:
                district = address_text.split(',')[0].strip()

            # Парсим параметры
            params = {}
            param_elements = await page.query_selector_all(
                '[data-marker*="params"] li, .item-params li, .params-paramsList li')
            for param in param_elements:
                text = await param.text_content()
                if text and ':' in text:
                    key, value = text.split(':', 1)
                    params[key.strip()] = value.strip()

            # Извлекаем этаж и количество комнат из параметров
            floor = params.get('Этаж', 'Не указано')
            rooms = params.get('Количество комнат', params.get('Комнаты', 'Не указано'))

            # Парсим условия
            conditions = {}
            condition_elements = await page.query_selector_all('[data-marker*="conditions"] li, .item-conditions li')
            for condition in condition_elements:
                text = await condition.text_content()
                if text and ':' in text:
                    key, value = text.split(':', 1)
                    conditions[key.strip()] = value.strip()

            # Извлекаем залог
            deposit = conditions.get('Залог', 'Не указано')

            # Парсим правила
            rules = {}
            rule_elements = await page.query_selector_all('[data-marker*="rules"] li, .item-rules li')
            for rule in rule_elements:
                text = await rule.text_content()
                if text:
                    rules[text.strip()] = "да"

            # Определяем правила по наличию текста
            children_allowed = "да" if any("дети" in key.lower() for key in rules.keys()) else "нет"
            animals_allowed = "да" if any("животн" in key.lower() for key in rules.keys()) else "нет"
            smoking_allowed = "да" if any("курен" in key.lower() for key in rules.keys()) else "нет"

            # Парсим фотографии
            images = await self.extract_images(page)

            # Формируем результат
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

            return result

        except Exception as e:
            print(f"Ошибка при парсинге {url}: {str(e)}")
            return None

        finally:
            await browser.close()
            await playwright.stop()


# Пример использования
async def main():
    parser = AvitoAsyncParser()

    # URL для парсинга
    url = "https://www.avito.ru/nizhniy_novgorod/kvartiry/4-k._kvartira_78_m_712_et._7599934578"

    # Парсим страницу
    result = await parser.parse_page(url)

    # Выводим результат в формате JSON
    if result:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("Не удалось распарсить страницу")


if __name__ == "__main__":
    asyncio.run(main())