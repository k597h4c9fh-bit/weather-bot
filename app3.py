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


HEADERS = {"User-Agent": "WeatherBot/1.0 github.com/k597h4c9fh-bit/weather-bot"}


def met_desc(code: str) -> str:
    c = code.split("_")[0]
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
    }.get(c, c)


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


async def weather_met(session, place):
    async with session.get(
        "https://api.met.no/weatherapi/locationforecast/2.0/compact",
        params={"lat": round(place["latitude"], 4), "lon": round(place["longitude"], 4)},
        headers=HEADERS,
    ) as r:
        data = await r.json(content_type=None)
    now = data["properties"]["timeseries"][0]["data"]
    t = now["instant"]["details"]
    sym = (now.get("next_1_hours") or now.get("next_6_hours"))["summary"]["symbol_code"]
    return (
        f"📍 {place['name']}, {place.get('country', '')}\n"
        f"{met_desc(sym)}\n"
        f"🌡 {t['air_temperature']:.0f}°C\n"
        f"💨 Ветер {t['wind_speed']:.1f} м/с"
    )


async def weather_openmeteo(session, place):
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


async def get_weather(city: str) -> str:
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            place = await geocode(session, city)
        except Exception as e:
            return f"Ошибка поиска города: {type(e).__name__}: {e}"
        if place is None:
            return "Не нашёл такой город 🤷 Попробуй написать иначе."
        try:
            return await weather_met(session, place)
        except Exception as e1:
            try:
                return await weather_openmeteo(session, place)
            except Exception as e2:
                return f"Ошибка 1: {type(e1).__name__}: {e1}\nОшибка 2: {e2}"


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
