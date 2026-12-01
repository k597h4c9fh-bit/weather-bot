import asyncio
import os

import aiohttp
from aiogram import Bot, Dispatcher
from aiohttp import web
from aiogram.filters import CommandStart
from aiogram.types import Message

TOKEN = os.getenv("BOT_TOKEN")  # токен от @BotFather
dp = Dispatcher()

WEATHER_CODES = {
    0: "Ясно ☀️", 1: "Преимущественно ясно 🌤", 2: "Переменная облачность ⛅",
    3: "Пасмурно ☁️", 45: "Туман 🌫", 48: "Изморозь 🌫",
    51: "Лёгкая морось 🌦", 53: "Морось 🌦", 55: "Сильная морось 🌧",
    61: "Небольшой дождь 🌦", 63: "Дождь 🌧", 65: "Сильный дождь 🌧",
    71: "Небольшой снег 🌨", 73: "Снег ❄️", 75: "Сильный снег ❄️",
    80: "Ливень 🌦", 81: "Ливень 🌧", 82: "Сильный ливень ⛈",
    95: "Гроза ⛈", 96: "Гроза с градом ⛈", 99: "Сильная гроза с градом ⛈",
}


async def weather_openmeteo(session, city: str):
    async with session.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": city, "count": 1, "language": "ru"},
    ) as r:
        geo = await r.json()
    results = geo.get("results")
    if not results:
        return None
    place = results[0]

    async with session.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": "temperature_2m,apparent_temperature,wind_speed_10m,weather_code",
            "wind_speed_unit": "ms",
            "timezone": "auto",
        },
    ) as r:
        data = await r.json()
    if "current" not in data:
        raise RuntimeError(f"Open-Meteo: {data.get('reason', data)}")
    w = data["current"]
    desc = WEATHER_CODES.get(w["weather_code"], "—")
    return (
        f"📍 {place['name']}, {place.get('country', '')}\n"
        f"{desc}\n"
        f"🌡 {w['temperature_2m']:.0f}°C (ощущается как {w['apparent_temperature']:.0f}°C)\n"
        f"💨 Ветер {w['wind_speed_10m']:.1f} м/с"
    )


async def weather_wttr(session, city: str):
    async with session.get(
        f"https://wttr.in/{city}",
        params={"format": "j1", "lang": "ru"},
    ) as r:
        data = await r.json(content_type=None)
    cur = data["current_condition"][0]
    area = data["nearest_area"][0]["areaName"][0]["value"]
    desc = (cur.get("lang_ru") or cur["weatherDesc"])[0]["value"]
    wind_ms = float(cur["windspeedKmph"]) / 3.6
    return (
        f"📍 {area}\n"
        f"{desc}\n"
        f"🌡 {cur['temp_C']}°C (ощущается как {cur['FeelsLikeC']}°C)\n"
        f"💨 Ветер {wind_ms:.1f} м/с"
    )


async def get_weather(city: str) -> str:
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            text = await weather_openmeteo(session, city)
            if text is None:
                return "Не нашёл такой город 🤷 Попробуй написать иначе."
            return text
        except Exception as e1:
            try:
                return await weather_wttr(session, city)
            except Exception as e2:
                return f"Ошибка 1: {e1}\nОшибка 2: {type(e2).__name__}: {e2}"


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer("Привет! Напиши название города, и я скажу погоду 🌍")


@dp.message()
async def weather(message: Message):
    if not message.text:
        return
    try:
        text = await get_weather(message.text.strip())
    except Exception as e:
        text = f"Ошибка: {type(e).__name__}: {e}"
    await message.answer(text)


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
