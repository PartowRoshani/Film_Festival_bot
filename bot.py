import hmac
import logging
import os
from datetime import date
from functools import wraps
from pathlib import Path

import psycopg2
import telebot
from telebot import types
from dotenv import load_dotenv

import database

load_dotenv(Path(__file__).resolve().parent / ".env")
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ALLOWED_TELEGRAM_USER_ID = os.getenv("ALLOWED_TELEGRAM_USER_ID", "").strip()

if not all((BOT_TOKEN, ADMIN_USERNAME, ADMIN_PASSWORD)):
    raise RuntimeError("Set BOT_TOKEN, ADMIN_USERNAME and ADMIN_PASSWORD in .env first.")

bot = telebot.TeleBot(BOT_TOKEN, threaded=False)
user_sessions = set()  # Local demo: logins reset when process restarts.

BTN_LOGIN = "🔐 ورود به سیستم"
BTN_DIRECTORS = "👤 نمایش کارگردان‌ها"
BTN_FILMS = "🎬 نمایش فیلم‌ها"
BTN_ADD_DIRECTOR = "➕ افزودن کارگردان"
BTN_ADD_FILM = "➕ افزودن فیلم"
BTN_SEARCH = "🔎 جستجوی فیلم"
BTN_BY_DIRECTOR = "📽 فیلم‌های کارگردان"
BTN_REPORT = "📊 گزارش کارگردان‌ها"
BTN_LOGOUT = "🚪 خروج از سیستم"
BTN_CANCEL = "لغو عملیات"


def permitted(message):
    if message.chat.type != "private":
        bot.reply_to(message, "برای امنیت، ربات را فقط در گفت‌وگوی خصوصی استفاده کنید.")
        return False
    if ALLOWED_TELEGRAM_USER_ID and str(message.from_user.id) != ALLOWED_TELEGRAM_USER_ID:
        bot.reply_to(message, "این حساب اجازه استفاده از ربات را ندارد.")
        return False
    return True


def is_logged_in(message):
    return message.from_user.id in user_sessions


def login_required(func):
    @wraps(func)
    def wrapper(message, *args, **kwargs):
        if not permitted(message):
            return
        if not is_logged_in(message):
            bot.send_message(message.chat.id, "ابتدا با دکمه ورود، وارد شوید.",
                             reply_markup=login_menu())
            return
        return func(message, *args, **kwargs)
    return wrapper


def login_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton(BTN_LOGIN))
    return kb


def main_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(types.KeyboardButton(BTN_DIRECTORS), types.KeyboardButton(BTN_FILMS))
    kb.add(types.KeyboardButton(BTN_ADD_DIRECTOR), types.KeyboardButton(BTN_ADD_FILM))
    kb.add(types.KeyboardButton(BTN_SEARCH), types.KeyboardButton(BTN_BY_DIRECTOR))
    kb.add(types.KeyboardButton(BTN_REPORT), types.KeyboardButton(BTN_LOGOUT))
    return kb


def send_menu(chat_id, greeting="مدیریت جشنواره فیلم؛ یک گزینه را انتخاب کنید:"):
    bot.send_message(chat_id, greeting, reply_markup=main_menu())


def ask_next(chat_id, prompt, handler, *args):
    sent = bot.send_message(chat_id, prompt + "\n\nبرای انصراف: /cancel",
                            reply_markup=types.ReplyKeyboardRemove())
    bot.register_next_step_handler(sent, handler, *args)


def step_text(message, prompt, same_handler, *args):
    """Read a next-step message; allow cancel/retry without losing the flow."""
    if not permitted(message):
        return None
    if message.text and message.text.strip() in ("/cancel", BTN_CANCEL):
        if is_logged_in(message):
            send_menu(message.chat.id, "عملیات لغو شد.")
        else:
            bot.send_message(message.chat.id, "عملیات لغو شد.", reply_markup=login_menu())
        return None
    if not is_logged_in(message) and same_handler not in (process_username, process_password):
        bot.send_message(message.chat.id, "ابتدا وارد شوید.", reply_markup=login_menu())
        return None
    if not message.text or not message.text.strip():
        ask_next(message.chat.id, prompt, same_handler, *args)
        return None
    return message.text.strip()


def retry(chat_id, prompt, handler, *args):
    ask_next(chat_id, "ورودی نامعتبر است. " + prompt, handler, *args)


def send_entries(chat_id, heading, entries):
    if not entries:
        bot.send_message(chat_id, "نتیجه‌ای پیدا نشد.", reply_markup=main_menu())
        return
    body = heading + "\n\n"
    for entry in entries:
        item = entry + "\n\n"
        if len(body) + len(item) > 3600:
            bot.send_message(chat_id, body)
            body = ""
        body += item
    bot.send_message(chat_id, body, reply_markup=main_menu())


def show_db_error(chat_id, exc):
    logging.error("PostgreSQL operation failed: %s", exc.__class__.__name__)
    code = getattr(exc, "pgcode", None)
    if code == "23503":
        message = "شناسه کارگردان وجود ندارد (خطای کلید خارجی)."
    elif code == "23505":
        message = "مقدار تکراری است (خطای UNIQUE یا شناسه)."
    elif code == "23514":
        message = "مقدار با محدودیت‌های جدول سازگار نیست."
    elif code == "23502":
        message = "یکی از فیلدهای الزامی خالی مانده است."
    else:
        message = "خطا هنگام ارتباط با پایگاه داده. تنظیمات و جدول‌ها را بررسی کنید."
    send_menu(chat_id, message)


@bot.message_handler(commands=["start", "help"])
def start_command(message):
    if not permitted(message):
        return
    if is_logged_in(message):
        send_menu(message.chat.id)
    else:
        bot.send_message(message.chat.id,
                         "به ربات مدیریت جشنواره فیلم خوش آمدید.\n"
                         "این ربات به جدول‌های director و film وصل می‌شود.\n"
                         "برای ادامه وارد شوید.", reply_markup=login_menu())


@bot.message_handler(commands=["id"])
def show_id(message):
    if message.chat.type == "private":
        bot.reply_to(message, f"Telegram user ID: {message.from_user.id}")


@bot.message_handler(commands=["cancel"])
def cancel_command(message):
    if not permitted(message):
        return
    bot.clear_step_handler_by_chat_id(message.chat.id)
    if is_logged_in(message):
        send_menu(message.chat.id, "عملیات لغو شد.")
    else:
        bot.send_message(message.chat.id, "عملیات لغو شد.", reply_markup=login_menu())


@bot.message_handler(func=lambda m: m.text == BTN_LOGIN)
def login_command(message):
    if not permitted(message):
        return
    ask_next(message.chat.id, "نام کاربری مدیر را بنویسید:", process_username)


def process_username(message):
    username = step_text(message, "نام کاربری را وارد کنید:", process_username)
    if username is None:
        return
    ask_next(message.chat.id, "رمز عبور مدیر را بنویسید:", process_password, username)


def process_password(message, username):
    password = step_text(message, "رمز عبور را وارد کنید:", process_password, username)
    if password is None:
        return
    # Passwords are sent as Telegram messages. Delete the message where permitted.
    try:
        bot.delete_message(message.chat.id, message.message_id)
    except Exception:
        pass
    if hmac.compare_digest(username, ADMIN_USERNAME) and hmac.compare_digest(password, ADMIN_PASSWORD):
        user_sessions.add(message.from_user.id)
        send_menu(message.chat.id, "ورود با موفقیت انجام شد.")
    else:
        bot.send_message(message.chat.id, "نام کاربری یا رمز عبور اشتباه است.",
                         reply_markup=login_menu())


@bot.message_handler(commands=["logout"])
@bot.message_handler(func=lambda m: m.text == BTN_LOGOUT)
@login_required
def logout_command(message):
    user_sessions.discard(message.from_user.id)
    bot.clear_step_handler_by_chat_id(message.chat.id)
    bot.send_message(message.chat.id, "از سیستم خارج شدید.", reply_markup=login_menu())


@bot.message_handler(commands=["menu"])
@login_required
def menu_command(message):
    send_menu(message.chat.id)


@bot.message_handler(func=lambda m: m.text == BTN_DIRECTORS)
@login_required
def show_directors(message):
    try:
        rows = database.get_directors()
        entries = [
            f"شناسه: {r['director_id']} | {r['first_name']} {r['last_name']}\n"
            f"ملیت: {r['nationality'] or 'ثبت نشده'}"
            for r in rows
        ]
        send_entries(message.chat.id, f"کارگردان‌ها ({len(rows)} مورد اول):", entries)
    except psycopg2.Error as exc:
        show_db_error(message.chat.id, exc)


@bot.message_handler(func=lambda m: m.text == BTN_FILMS)
@login_required
def show_films(message):
    try:
        rows = database.get_films()
        entries = [
            f"#{r['film_id']} | {r['title']} ({r['production_year']})\n"
            f"کارگردان: {r['director_name']} [#{r['director_id']}]\n"
            f"ژانر: {r['primary_genre']} | مدت: {r['runtime_minutes']} دقیقه"
            for r in rows
        ]
        send_entries(message.chat.id, f"فیلم‌ها با JOIN کارگردان ({len(rows)} مورد اول):", entries)
    except psycopg2.Error as exc:
        show_db_error(message.chat.id, exc)


@bot.message_handler(func=lambda m: m.text == BTN_SEARCH)
@login_required
def search_command(message):
    ask_next(message.chat.id, "بخشی از عنوان فیلم یا نام کارگردان را وارد کنید:", process_search)


def process_search(message):
    keyword = step_text(message, "عبارت جست‌وجو را وارد کنید:", process_search)
    if keyword is None:
        return
    if len(keyword) > 100:
        return retry(message.chat.id, "عبارت کوتاه‌تری وارد کنید:", process_search)
    try:
        rows = database.search_films(keyword)
        entries = [
            f"#{r['film_id']} | {r['title']}\n"
            f"کارگردان: {r['director_name']} | سال: {r['production_year']}"
            for r in rows
        ]
        send_entries(message.chat.id, f"نتیجه جست‌وجو برای «{keyword}»:", entries)
    except psycopg2.Error as exc:
        show_db_error(message.chat.id, exc)


@bot.message_handler(func=lambda m: m.text == BTN_BY_DIRECTOR)
@login_required
def by_director_command(message):
    ask_next(message.chat.id, "شناسه کارگردان را وارد کنید (مثلاً 1):", process_by_director)


def process_by_director(message):
    text = step_text(message, "شناسه کارگردان را وارد کنید:", process_by_director)
    if text is None:
        return
    if not text.isdecimal() or int(text) < 1:
        return retry(message.chat.id, "شناسه باید عدد مثبت باشد:", process_by_director)
    try:
        director = database.get_director(int(text))
        if not director:
            return send_menu(message.chat.id, "کارگردانی با این شناسه وجود ندارد.")
        rows = database.get_films_by_director(int(text))
        entries = [f"#{r['film_id']} | {r['title']} ({r['production_year']})" for r in rows]
        send_entries(message.chat.id,
                     f"فیلم‌های {director['first_name']} {director['last_name']}:", entries)
    except psycopg2.Error as exc:
        show_db_error(message.chat.id, exc)


@bot.message_handler(func=lambda m: m.text == BTN_REPORT)
@login_required
def report_command(message):
    try:
        counts = database.get_counts()
        rows = database.get_director_film_counts()
        entries = [
            f"#{r['director_id']} | {r['first_name']} {r['last_name']}: {r['film_count']} فیلم"
            for r in rows
        ]
        send_entries(message.chat.id,
                     f"گزارش GROUP BY + LEFT JOIN\n"
                     f"کل کارگردان‌ها: {counts['director_count']}\n"
                     f"کل فیلم‌ها: {counts['film_count']}", entries)
    except psycopg2.Error as exc:
        show_db_error(message.chat.id, exc)


@bot.message_handler(func=lambda m: m.text == BTN_ADD_DIRECTOR)
@login_required
def add_director_command(message):
    ask_next(message.chat.id, "نام کارگردان (First name):", director_first)


def director_first(message):
    first = step_text(message, "نام کارگردان را وارد کنید:", director_first)
    if first is None:
        return
    if len(first) > 80:
        return retry(message.chat.id, "نام باید حداکثر ۸۰ حرف باشد:", director_first)
    ask_next(message.chat.id, "نام خانوادگی کارگردان (Last name):", director_last, first)


def director_last(message, first):
    last = step_text(message, "نام خانوادگی را وارد کنید:", director_last, first)
    if last is None:
        return
    if len(last) > 80:
        return retry(message.chat.id, "نام خانوادگی باید حداکثر ۸۰ حرف باشد:", director_last, first)
    ask_next(message.chat.id,
             "تاریخ تولد به صورت YYYY-MM-DD (اگر نمی‌دانی - بنویس):",
             director_birth, first, last)


def director_birth(message, first, last):
    raw = step_text(message, "تاریخ تولد را وارد کنید یا - بنویسید:",
                    director_birth, first, last)
    if raw is None:
        return
    if raw == "-":
        birth = None
    else:
        try:
            birth = date.fromisoformat(raw)
        except ValueError:
            return retry(message.chat.id, "تاریخ را به شکل YYYY-MM-DD وارد کنید:",
                         director_birth, first, last)
    ask_next(message.chat.id,
             "ملیت (مثلاً Iranian؛ اگر نمی‌دانی - بنویس):",
             director_nationality, first, last, birth)


def director_nationality(message, first, last, birth):
    nationality = step_text(message, "ملیت را وارد کنید یا - بنویسید:",
                            director_nationality, first, last, birth)
    if nationality is None:
        return
    if len(nationality) > 80:
        return retry(message.chat.id, "ملیت باید حداکثر ۸۰ حرف باشد:",
                     director_nationality, first, last, birth)
    try:
        new_id = database.add_director(first, last, birth,
                                       None if nationality == "-" else nationality)
        send_menu(message.chat.id,
                  f"کارگردان «{first} {last}» ثبت شد.\nشناسه جدید: {new_id}\n"
                  f"حالا می‌توانی با همین شناسه فیلم ثبت کنی.")
    except psycopg2.Error as exc:
        show_db_error(message.chat.id, exc)


@bot.message_handler(func=lambda m: m.text == BTN_ADD_FILM)
@login_required
def add_film_command(message):
    ask_next(message.chat.id, "شناسه کارگردان (Director ID) را وارد کنید:", film_director)


def film_director(message):
    raw = step_text(message, "شناسه کارگردان را وارد کنید:", film_director)
    if raw is None:
        return
    if not raw.isdecimal() or int(raw) < 1:
        return retry(message.chat.id, "شناسه باید عدد مثبت باشد:", film_director)
    director_id = int(raw)
    try:
        director = database.get_director(director_id)
    except psycopg2.Error as exc:
        return show_db_error(message.chat.id, exc)
    if not director:
        return retry(message.chat.id,
                     "چنین کارگردانی وجود ندارد. شناسه معتبر وارد کنید:", film_director)
    ask_next(message.chat.id,
             f"کارگردان: {director['first_name']} {director['last_name']}\nعنوان فیلم:",
             film_title, director_id)


def film_title(message, director_id):
    title = step_text(message, "عنوان فیلم را وارد کنید:", film_title, director_id)
    if title is None:
        return
    if len(title) > 200:
        return retry(message.chat.id, "عنوان باید حداکثر ۲۰۰ حرف باشد:",
                     film_title, director_id)
    ask_next(message.chat.id, "سال تولید (مثلاً 2026):", film_year, director_id, title)


def film_year(message, director_id, title):
    raw = step_text(message, "سال تولید را وارد کنید:", film_year, director_id, title)
    if raw is None:
        return
    if not raw.isdecimal() or not (1888 <= int(raw) <= 2100):
        return retry(message.chat.id, "سال معتبر بین 1888 تا 2100 وارد کنید:",
                     film_year, director_id, title)
    ask_next(message.chat.id, "مدت فیلم به دقیقه (مثلاً 95):",
             film_runtime, director_id, title, int(raw))


def film_runtime(message, director_id, title, year):
    raw = step_text(message, "مدت فیلم را وارد کنید:",
                    film_runtime, director_id, title, year)
    if raw is None:
        return
    if not raw.isdecimal() or not (1 <= int(raw) <= 600):
        return retry(message.chat.id, "مدت باید عدد مثبت تا ۶۰۰ دقیقه باشد:",
                     film_runtime, director_id, title, year)
    ask_next(message.chat.id, "ژانر (مثلاً Drama):",
             film_genre, director_id, title, year, int(raw))


def film_genre(message, director_id, title, year, runtime):
    genre = step_text(message, "ژانر فیلم را وارد کنید:",
                      film_genre, director_id, title, year, runtime)
    if genre is None:
        return
    if len(genre) > 80:
        return retry(message.chat.id, "ژانر باید حداکثر ۸۰ حرف باشد:",
                     film_genre, director_id, title, year, runtime)
    ask_next(message.chat.id, "کشور تولید (مثلاً Iran):",
             film_country, director_id, title, year, runtime, genre)


def film_country(message, director_id, title, year, runtime, genre):
    country = step_text(message, "کشور تولید را وارد کنید:",
                        film_country, director_id, title, year, runtime, genre)
    if country is None:
        return
    if len(country) > 80:
        return retry(message.chat.id, "کشور تولید باید حداکثر ۸۰ حرف باشد:",
                     film_country, director_id, title, year, runtime, genre)
    ask_next(message.chat.id,
             "خلاصه داستان (اختیاری؛ برای رد شدن - بنویس):",
             film_synopsis, director_id, title, year, runtime, genre, country)


def film_synopsis(message, director_id, title, year, runtime, genre, country):
    synopsis = step_text(message, "خلاصه را وارد کنید یا - بنویسید:",
                         film_synopsis, director_id, title, year, runtime, genre, country)
    if synopsis is None:
        return
    if len(synopsis) > 1500:
        return retry(message.chat.id, "خلاصه کوتاه‌تر وارد کنید:",
                     film_synopsis, director_id, title, year, runtime, genre, country)
    try:
        film_id = database.add_film(director_id, title, year, runtime,
                                    genre, country, None if synopsis == "-" else synopsis)
        send_menu(message.chat.id,
                  f"فیلم «{title}» با موفقیت ثبت شد.\n"
                  f"شناسه فیلم: {film_id}\nشناسه کارگردان: {director_id}\n"
                  f"برای دیدن JOIN، دکمه «نمایش فیلم‌ها» را بزن.")
    except psycopg2.Error as exc:
        show_db_error(message.chat.id, exc)


@bot.message_handler(content_types=["text"], func=lambda m: True)
def unknown_text(message):
    if not permitted(message):
        return
    if is_logged_in(message):
        send_menu(message.chat.id, "از دکمه‌های منو استفاده کنید.")
    else:
        bot.send_message(message.chat.id, "برای شروع /start را بزنید.",
                         reply_markup=login_menu())


if __name__ == "__main__":
    database.check_schema()
    logging.info("Connected to existing Phase IV schema; Telegram polling is starting.")
    bot.infinity_polling(skip_pending=True, timeout=20, long_polling_timeout=20)
