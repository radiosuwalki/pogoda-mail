import os
import smtplib
import ssl
import time
from email.mime.text import MIMEText

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ===== SMTP =====
SMTP_SERVER = os.getenv("SMTP_SERVER")
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
RECIPIENTS = os.getenv("RECIPIENTS")

# ===== SUWAŁKI =====
CITY = "Suwałki"
LAT = 54.102
LON = 22.930


def get_weather():
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": LAT,
        "longitude": LON,
        "hourly": "temperature_2m,precipitation",
        "forecast_days": 1,
        "timezone": "Europe/Warsaw",
    }

    retry = Retry(
        total=4,
        connect=4,
        read=4,
        status=4,
        backoff_factor=2,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
        raise_on_status=False,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))

    response = session.get(url, params=params, timeout=(10, 30))
    response.raise_for_status()
    data = response.json()

    if "hourly" not in data:
        raise RuntimeError(f"API pogody nie zwróciło danych godzinowych: {data}")

    hourly = data["hourly"]
    required = ("temperature_2m", "precipitation", "time")
    if any(key not in hourly or not hourly[key] for key in required):
        raise RuntimeError("API pogody zwróciło niekompletne dane.")

    return hourly


def build_report(data):
    temps = data["temperature_2m"][:24]
    rain = data["precipitation"][:24]
    times = data["time"][:24]

    tmin = min(temps)
    tmax = max(temps)

    rain_hours = []
    for i, amount in enumerate(rain):
        if amount > 0:
            rain_hours.append(times[i][11:16])

    if rain_hours:
        rain_text = "🌧 Opady możliwe około: " + ", ".join(rain_hours)
    else:
        rain_text = "☀️ Brak opadów w ciągu dnia"

    if tmax <= 0:
        day_type = "❄️ Mroźnie"
    elif tmax < 10:
        day_type = "🧥 Chłodno"
    elif tmax < 20:
        day_type = "🌤 Łagodnie"
    else:
        day_type = "☀️ Ciepło"

    return f"""
🌤 Pogoda na dziś – {CITY}

🌡 Min: {tmin:.1f}°C
🌡 Max: {tmax:.1f}°C

📌 Typ dnia: {day_type}

📍 {rain_text}

Miłego dnia!
"""


def send_email(body):
    missing = [
        name for name, value in {
            "SMTP_SERVER": SMTP_SERVER,
            "SMTP_USER": SMTP_USER,
            "SMTP_PASS": SMTP_PASS,
            "RECIPIENTS": RECIPIENTS,
        }.items() if not value
    ]
    if missing:
        raise RuntimeError("Brak wymaganych sekretów GitHub: " + ", ".join(missing))

    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = f"Pogoda – {CITY}"
    msg["From"] = SMTP_USER
    msg["To"] = RECIPIENTS

    context = ssl.create_default_context()
    recipients = [address.strip() for address in RECIPIENTS.split(",") if address.strip()]

    # Krótkie ponowienia przy chwilowych problemach z serwerem pocztowym.
    last_error = None
    for attempt in range(3):
        try:
            with smtplib.SMTP_SSL(
                SMTP_SERVER, SMTP_PORT, context=context, timeout=30
            ) as server:
                server.login(SMTP_USER, SMTP_PASS)
                server.sendmail(SMTP_USER, recipients, msg.as_string())
            return
        except (OSError, smtplib.SMTPException) as error:
            last_error = error
            if attempt < 2:
                wait_seconds = 5 * (attempt + 1)
                print(
                    f"Błąd wysyłki e-mail (próba {attempt + 1}/3): "
                    f"{error}. Ponawiam za {wait_seconds} s."
                )
                time.sleep(wait_seconds)

    raise last_error


def main():
    data = get_weather()
    report = build_report(data)
    send_email(report)
    print("OK - wysłano pogodę")


if __name__ == "__main__":
    main()
