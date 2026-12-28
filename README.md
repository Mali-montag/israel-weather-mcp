<div dir="rtl">

# 🌦️ Israel Weather MCP

צ'אט בטרמינל שעונה על שאלות מזג אוויר בישראל בשפה חופשית.
במקום לפנות ל-API, המודל מפעיל דפדפן אמיתי, מחפש את העיר באתר [Weather2day](https://www.weather2day.co.il/forecast), קורא את התחזית ועונה לפיה.

הפרויקט נבנה במסגרת קורס AI, כתרגול בפיתוח שרת MCP ובשליטה בדפדפן באמצעות Playwright.

## 💬 דוגמה

</div>

```text
Query: האם יירד גשם מחר בתל אביב?

[Calling tool weather_Israel__open_weather_forecast_israel with args {}]
[Calling tool weather_Israel__enter_weather_forecast_city_israel with args {'city': 'תל אביב'}]
[Calling tool weather_Israel__select_weather_forecast_city_israel with args {}]
[Calling tool weather_Israel__get_weather_forecast_content_israel with args {}]
כן, מחר (יום שלישי, 29/12) צפוי לרדת גשם בתל אביב.
```

<div dir="rtl">

### שאלות נוספות שאפשר לשאול

- מה התחזית מחר בחיפה?
- מה הטמפרטורה עכשיו בירושלים?
- באיזה יום השבוע יהיה הכי חם באילת?
- What is the weather in California?

## ⚙️ איך זה עובד

1. המשתמשת כותבת שאלה בצ'אט.
2. ה-Host שולח ל-Gemini את השאלה ואת רשימת הכלים הזמינים.
3. המודל מבקש להפעיל כלי, ה-Host מפעיל אותו דרך MCP ומחזיר למודל את התוצאה.
4. השלב הקודם חוזר עד שיש למודל מספיק מידע, ואז הוא עונה.

### הכלים של שרת ישראל

| סדר | כלי | תפקיד |
|---|---|---|
| 1 | `open_weather_forecast_israel` | פותח דפדפן בדף התחזית |
| 2 | `enter_weather_forecast_city_israel` | מקליד את שם העיר בשדה החיפוש |
| 3 | `select_weather_forecast_city_israel` | בוחר את העיר מהרשימה הנפתחת |
| 4 | `get_weather_forecast_content_israel` | מחלץ מהדף טקסט נקי: מצב נוכחי, אזהרות, תחזית יומית ושעתית |

## 🗂️ מבנה הפרויקט

| קובץ | תפקיד |
|---|---|
| `host.py` | הצ'אט: מחבר בין המודל לבין שרתי ה-MCP |
| `client.py` | לקוח MCP גנרי |
| `weather_Israel.py` | שרת MCP לתחזית בישראל, באמצעות Playwright |
| `weather_USA.py` | שרת MCP לתחזית בארה"ב, באמצעות API |

## 🚀 התקנה והרצה

**דרישות מקדימות:** [uv](https://docs.astral.sh/uv/) ומפתח API של Gemini, שאפשר ליצור ב-[Google AI Studio](https://aistudio.google.com).

1. התקנת התלויות והדפדפן:

</div>

```bash
uv sync
uv run playwright install chromium
```

<div dir="rtl">

2. יצירת קובץ `.env` בתיקיית הפרויקט:

</div>

```text
GEMINI_API_KEY=your-key-here
```

<div dir="rtl">

3. הרצה:

</div>

```bash
uv run host.py
```

<div dir="rtl">

כותבים שאלה ולוחצים Enter. ליציאה כותבים `quit`.
בזמן שאלה על ישראל ייפתח חלון דפדפן, ואין לסגור אותו עד שמתקבלת תשובה.

## 🧠 החלטות עיצוב

- **בחירת העיר:** הפריט הראשון ברשימה אינו תמיד העיר עצמה. למשל, בחיפוש "חיפה" מופיע קודם "חוף הסטודנטים, חיפה". לכן הכלי מעדיף שם זהה, אחר כך שם שמתחיל בעיר שהוקלדה, ורק אז את הפריט הראשון.
- **דפדפן אחד לכל השיחה:** הדפדפן נשאר פתוח בין הכלים, כי כל כלי ממשיך מהמקום שבו הקודם עצר.
- **ניקוי התוכן:** למודל נשלחים רק נתוני התחזית, בלי תפריטים ופרסומות.
- **מודל השפה:** התבנית המקורית נכתבה עבור Claude, והותאמה כאן ל-Gemini.

## ⚠️ מגבלות

- הכלים תלויים במבנה האתר, ושינוי בו עלול לדרוש עדכון של הקוד.
- שגיאת `503` פירושה עומס זמני ב-Gemini, ושגיאת `429` פירושה חריגה ממכסת הפניות. בשני המקרים כדאי להמתין מעט ולנסות שוב.
- אימות תעודות ה-SSL בפנייה ל-Gemini מבוטל (`verify=False`) כדי לאפשר עבודה עם נטפרי. ברשת רגילה מומלץ להסיר את ההגדרה.

## 🛠️ טכנולוגיות

Python · MCP SDK · Playwright · Google Gemini · uv

</div>
