from zoneinfo import ZoneInfo
from urllib.parse import quote

CAFE_NAME = "Львівська Кава"

# ---------- Контакти (заміни адресу на справжню!) ----------
ADDRESS = "м. Львів, вул. Антоновича, 22"
PHONE_DISPLAY = "098 068 0608"
INSTAGRAM = "LVIV_CAFE"
TIKTOK = "LVIV_CAFE"
BOT_USERNAME = "lviv_kava_bot"

GOOGLE_MAPS_URL = "https://www.google.com/maps?ftid=0x473ae71ae7fe6089:0x10bd89965ffd865c"
INSTAGRAM_URL = f"https://instagram.com/{INSTAGRAM}"
TIKTOK_URL = f"https://www.tiktok.com/@{TIKTOK}"
BOT_URL = f"https://t.me/{BOT_USERNAME}"


def apple_maps_url() -> str:
    return "https://maps.apple.com/?q=" + quote(f"{CAFE_NAME} {ADDRESS}")


# ---------- Фото (шлях від папки проєкту) ----------
PHOTO_CAFE = "media/cafe.jpg"
PHOTO_LOCATION = "media/cafe.jpg"

# ---------- Тексти ----------
WELCOME_TEXT = f"Вітаємо у «{CAFE_NAME}» ☕\nОберіть, що вас цікавить:"

# ---------- Меню (демо-позиції; перші три вже були) ----------
MENU = {
    "latte": ("☕ Лате", 85),
    "cappuccino": ("☕ Капучино", 80),
    "espresso": ("☕ Еспресо", 50),
    "americano": ("☕ Американо", 55),
    "croissant": ("🥐 Круасан", 60),
    "cheesecake": ("🍰 Чізкейк", 95),
    "tiramisu": ("🍮 Тірамісу", 110),
}

CATEGORIES = {
    "drinks": ("☕ Напої", ["latte", "cappuccino", "espresso", "americano"]),
    "desserts": ("🥐 Десерти", ["croissant", "cheesecake", "tiramisu"]),
}
# ---------- Час і розрахунок готовності ----------
TIMEZONE = "Europe/Kyiv"
TZ = ZoneInfo(TIMEZONE)

# час = БАЗА + сума(хв на одиницю категорії × кількість) + черга
READY_BASE_MIN = 3                                # підготовка, касa
READY_MIN_PER_ITEM = {"drinks": 3, "desserts": 1}   # хв на одиницю за категорією
READY_QUEUE_MIN_PER_ORDER = 1                     # +хв за кожне активне замовлення
READY_QUEUE_CAP_MIN = 15                          # максимум надбавки за чергу
READY_ROUND_TO = 5                                # округлення вгору до N хв
ACTIVE_ORDER_WINDOW_MIN = 30                      # скільки хв замовлення вважається в черзі
# ---------- Очищення чату і опис бота ----------
KEEP_ONLY_LAST_CONFIRMATION = True

BOT_DESCRIPTION = (
    f"Вітаємо у «{CAFE_NAME}» ☕\n"
    "Тут можна переглянути меню, зробити замовлення і дізнатися час готовності.\n\n"
    "Для початку натисніть «Start» (Почати) внизу екрана."
)
BOT_SHORT_DESCRIPTION = "Меню і замовлення кав'ярні. Натисніть Start, щоб почати."