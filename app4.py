import asyncio
import os
from datetime import datetime, timedelta, timezone

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiohttp import web

try:
    from zoneinfo import ZoneInfo
except ImportError:  # на всякий случай
    ZoneInfo = None

TOKEN = os.getenv("BOT_TOKEN")  # токен от @BotFather
dp = Dispatcher()

HEADERS = {"User-Agent": "WeatherBot/1.0 github.com/k597h4c9fh-bit/weather-bot"}
WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

# последний город каждого пользователя (хранится, пока бот работает)
user_places = {}

KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [
            InlineKeyboardButton(text="Сейчас", callback_data="now"),
            InlineKeyboardButton(text="Завтра", callback_data="tom"),
            InlineKeyboardButton(text="Неделя", callback_data="week"),
        ]
    ]
)


def met_desc(code: str) -> str:
    c = (code or "").split("_")[0]
    if "thunder" in c:
        return "Гроза ⛈"
    if "sleet" in c:
        return "Мокрый снег 🌨"
    if "snow" in c:
        return "Снег ❄️"
    if "rain" in c:
        if "light" in c:
            return "Небольшой дождь 🌦"
        if "heavy" in c:
            return "Сильный дождь 🌧"
        return "Дождь 🌧"
    return {
        "clearsky": "Ясно ☀️",
        "fair": "Малооблачно 🌤",
        "partlycloudy": "Переменная облачность ⛅",
        "cloudy": "Пасмурно ☁️",
        "fog": "Туман 🌫",
    }.get(c, c or "—")


def get_tz(place):
    name = place.get("timezone")
    if ZoneInfo and name:
        try:
            return ZoneInfo(name)
        except Exception:
            pass
    return timezone.utc


async def geocode(session, city: str):
    async with session.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": city, "count": 1, "language": "ru"},
    ) as r:
        geo = await r.json()
    if "results" not in geo and geo.get("error"):
        raise RuntimeError(f"Геокодер: {geo.get('reason')}")
    results = geo.get("results")
    return results[0] if results else None


async def fetch_series(session, place):
    """Список прогнозов: (время, температура, ветер, код погоды)."""
    async with session.get(
        "https://api.met.no/weatherapi/locationforecast/2.0/compact",
        params={
            "lat": round(place["latitude"], 4),
            "lon": round(place["longitude"], 4),
        },
        headers=HEADERS,
    ) as r:
        data = await r.json(content_type=None)

    tz = get_tz(place)
    series = []
    for item in data["properties"]["timeseries"]:
        t = datetime.fromisoformat(item["time"].replace("Z", "+00:00")).astimezone(tz)
        d = item["data"]
        det = d["instant"]["details"]
        sym = None
        for key in ("next_1_hours", "next_6_hours", "next_12_hours"):
            if key in d:
                sym = d[key]["summary"]["symbol_code"]
                break
        series.append((t, det["air_temperature"], det.get("wind_speed", 0), sym))
    return series


def title(place):
    return f"📍 {place['name']}, {place.get('country', '')}"


def text_now(place, series):
    t, temp, wind, sym = series[0]
    return (
        f"{title(place)}\n"
        f"{met_desc(sym)}\n"
        f"🌡 {temp:.0f}°C\n"
        f"💨 Ветер {wind:.1f} м/с"
    )


def text_tomorrow(place, series):
    tz = get_tz(place)
    day = (datetime.now(tz) + timedelta(days=1)).date()
    entries = [e for e in series if e[0].date() == day]
    if not entries:
        return "Нет данных на завтра 🤷"

    temps = [e[1] for e in entries]
    wind = max(e[2] for e in entries)
    lines = [
        f"{title(place)}",
        f"Завтра, {day.day:02d}.{day.month:02d} ({WEEKDAYS[day.weekday()]})",
        f"🌡 от {min(temps):.0f} до {max(temps):.0f}°C, 💨 ветер до {wind:.0f} м/с",
        "",
    ]
    parts = [("🌙 Ночь", 3), ("🌅 Утро", 9), ("☀️ День", 15), ("🌆 Вечер", 21)]
    for name, hour in parts:
        e = min(entries, key=lambda x: abs(x[0].hour - hour))
        lines.append(f"{name}: {e[1]:.0f}°C, {met_desc(e[3])}")
    return "\n".join(lines)


def text_week(place, series):
    tz = get_tz(place)
    today = datetime.now(tz).date()
    lines = [f"{title(place)}", "Прогноз на неделю:", ""]
    for i in range(7):
        day = today + timedelta(days=i)
        entries = [e for e in series if e[0].date() == day]
        if not entries:
            break
        temps = [e[1] for e in entries]
        noon = min(entries, key=lambda x: abs(x[0].hour - 13))
        lines.append(
            f"{WEEKDAYS[day.weekday()]} {day.day:02d}.{day.month:02d}: "
            f"{min(temps):.0f}…{max(temps):.0f}°C, {met_desc(noon[3])}"
        )
    return "\n".join(lines)


BUILDERS = {"now": text_now, "tom": text_tomorrow, "week": text_week}

WORD_TO_MODE = {
    "сейчас": "now",
    "сегодня": "now",
    "завтра": "tom",
    "неделя": "week",
    "неделю": "week",
    "неделе": "week",
}


async def build_text(place, mode: str) -> str:
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        series = await fetch_series(session, place)
    return BUILDERS[mode](place, series)


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Привет! Напиши название города, и я пришлю погоду 🌍\n\n"
        "Можно сразу с запросом: «Одесса завтра» или «Одесса неделя».\n"
        "Или нажимай кнопки под сообщением."
    )


@dp.message()
async def on_text(message: Message):
    if not message.text:
        return

    words = message.text.strip().split()
    mode = "now"
    if len(words) > 1 and words[-1].lower() in WORD_TO_MODE:
        mode = WORD_TO_MODE[words[-1].lower()]
        words = words[:-1]
    city = " ".join(words)

    try:
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            place = await geocode(session, city)
        if place is None:
            await message.answer("Не нашёл такой город 🤷 Попробуй написать иначе.")
            return
        user_places[message.chat.id] = place
        text = await build_text(place, mode)
    except Exception as e:
        text = f"Ошибка: {type(e).__name__}: {e}"
        await message.answer(text)
        return

    await message.answer(text, reply_markup=KEYBOARD)


@dp.callback_query(F.data.in_({"now", "tom", "week"}))
async def on_button(call: CallbackQuery):
    place = user_places.get(call.message.chat.id)
    if place is None:
        await call.answer("Напиши название города заново 🌍", show_alert=True)
        return
    try:
        text = await build_text(place, call.data)
    except Exception as e:
        await call.answer(f"Ошибка: {type(e).__name__}", show_alert=True)
        return
    try:
        await call.message.edit_text(text, reply_markup=KEYBOARD)
    except Exception:
        pass  # тот же текст, менять нечего
    await call.answer()


async def health(request):
    return web.Response(text="ok")


async def main():
    # маленький веб-сервер, чтобы бесплатный Render считал сервис живым
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", 10000)))
    await site.start()

    bot = Bot(TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
