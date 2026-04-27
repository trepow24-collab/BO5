import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
import sqlite3
import time
import os
import sys
import json
import random
import threading
from datetime import datetime

TOKEN = "8032107570:AAHNjjbH37w9aYDSeBNfSa7YFLlkiEdjRCk"
OWNER_ID = 8580974325

bot = telebot.TeleBot(TOKEN)

# БД для каналов и статистики
conn = sqlite3.connect('channels.db', check_same_thread=False)
cursor = conn.cursor()
cursor.execute('''
CREATE TABLE IF NOT EXISTS channels (
    channel_id TEXT PRIMARY KEY,
    channel_title TEXT,
    channel_username TEXT,
    invite_link TEXT,
    added_date INTEGER,
    is_required INTEGER DEFAULT 1
)
''')
cursor.execute('''
CREATE TABLE IF NOT EXISTS stats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT,
    first_name TEXT,
    last_name TEXT,
    action TEXT,
    timestamp INTEGER
)
''')
cursor.execute('''
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    last_name TEXT,
    first_seen INTEGER,
    last_seen INTEGER
)
''')
cursor.execute('''
CREATE TABLE IF NOT EXISTS user_temp (
    user_id INTEGER PRIMARY KEY,
    action_type TEXT,
    step INTEGER,
    data TEXT
)
''')
cursor.execute('''
CREATE TABLE IF NOT EXISTS online_buttons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    button_text TEXT,
    button_callback TEXT,
    action_type TEXT,
    created_by INTEGER,
    created_date INTEGER
)
''')
conn.commit()

# Хранилище для временных данных
user_data = {}

# ---------- РАБОТА СО СТАТИСТИКОЙ ----------
def add_stats(user_id, username, first_name, last_name, action):
    try:
        cursor.execute(
            "INSERT INTO stats (user_id, username, first_name, last_name, action, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, username, first_name, last_name, action, int(time.time()))
        )
        conn.commit()
    except:
        pass

def update_user(user_id, username, first_name, last_name):
    try:
        cursor.execute(
            "INSERT OR REPLACE INTO users (user_id, username, first_name, last_name, first_seen, last_seen) VALUES (?, ?, ?, ?, COALESCE((SELECT first_seen FROM users WHERE user_id=?), ?), ?)",
            (user_id, username, first_name, last_name, user_id, int(time.time()), int(time.time()))
        )
        conn.commit()
    except:
        pass

def get_stats():
    total_users = cursor.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    today = int(time.time()) - 86400
    today_users = cursor.execute("SELECT COUNT(*) FROM users WHERE last_seen > ?", (today,)).fetchone()[0]
    total_channels = cursor.execute("SELECT COUNT(*) FROM channels").fetchone()[0]
    total_buttons = cursor.execute("SELECT COUNT(*) FROM online_buttons").fetchone()[0]
    return {
        'total_users': total_users,
        'today_users': today_users,
        'total_channels': total_channels,
        'total_buttons': total_buttons
    }

# ---------- РАБОТА С КАНАЛАМИ ----------
def add_channel_auto(channel_id, title, username, invite_link=None, is_required=1):
    try:
        cursor.execute(
            "INSERT OR REPLACE INTO channels (channel_id, channel_title, channel_username, invite_link, added_date, is_required) VALUES (?, ?, ?, ?, ?, ?)",
            (str(channel_id), title, username, invite_link, int(time.time()), is_required)
        )
        conn.commit()
        return True
    except:
        return False

def update_channel_link(channel_id, invite_link):
    try:
        cursor.execute("UPDATE channels SET invite_link = ? WHERE channel_id = ?", (invite_link, str(channel_id)))
        conn.commit()
        return True
    except:
        return False

def update_channel_required(channel_id, is_required):
    try:
        cursor.execute("UPDATE channels SET is_required = ? WHERE channel_id = ?", (is_required, str(channel_id)))
        conn.commit()
        return True
    except:
        return False

def remove_channel(channel_id):
    cursor.execute("DELETE FROM channels WHERE channel_id = ?", (str(channel_id),))
    conn.commit()
    return cursor.rowcount > 0

def get_all_channels(required_only=False):
    if required_only:
        cursor.execute("SELECT channel_id, channel_title, channel_username, invite_link FROM channels WHERE is_required = 1")
    else:
        cursor.execute("SELECT channel_id, channel_title, channel_username, invite_link FROM channels")
    return cursor.fetchall()

def get_random_channels(count=4):
    channels = get_all_channels(required_only=True)
    if len(channels) <= count:
        return channels
    return random.sample(channels, count)

def check_subscriptions(user_id, channels):
    not_subscribed = []
    for ch_id, title, username, invite_link in channels:
        try:
            member = bot.get_chat_member(ch_id, user_id)
            if member.status not in ['member', 'administrator', 'creator']:
                not_subscribed.append((ch_id, title, username, invite_link))
        except:
            not_subscribed.append((ch_id, title, username, invite_link))
    return not_subscribed

def get_subscribe_keyboard(channels, callback_suffix=""):
    markup = InlineKeyboardMarkup(row_width=1)
    for ch_id, title, username, invite_link in channels:
        if invite_link:
            link = invite_link
            button_text = f"📢 ПОДПИСАТЬСЯ: {title or 'Канал'}"
        elif username:
            link = f"https://t.me/{username}"
            button_text = f"📢 ПОДПИСАТЬСЯ: {title or username}"
        else:
            link = None
            button_text = f"❌ {title or 'Канал'} (нет ссылки)"
        if link:
            markup.add(InlineKeyboardButton(button_text, url=link))
    
    markup.add(InlineKeyboardButton("✅ ПРОВЕРИТЬ ПОДПИСКУ", callback_data=f"check_subs_{callback_suffix}"))
    return markup

# ---------- ОБРАБОТЧИК ПОДПИСОК ----------
def handle_action_with_subs(user_id, chat_id, message_id, action_type, action_data=None):
    random_channels = get_random_channels(4)
    
    if not random_channels or len(random_channels) < 4:
        bot.send_message(chat_id, "❌ Нет доступных каналов для подписки! Обратитесь к администратору.")
        return False
    
    user_data[user_id] = {
        'action_type': action_type,
        'action_data': action_data,
        'channels': [(ch[0], ch[1], ch[2], ch[3]) for ch in random_channels]
    }
    
    not_subscribed = check_subscriptions(user_id, random_channels)
    
    if not_subscribed:
        markup = get_subscribe_keyboard(not_subscribed, f"{action_type}_{user_id}")
        
        text = "🚫 **ДОСТУП ЗАПРЕЩЁН**\n\n"
        text += "📌 **Чтобы продолжить, подпишитесь на спонсоров:**\n\n"
        for ch_id, title, username_ch, invite_link in not_subscribed:
            text += f"🔹 **{title or 'Канал'}**\n"
            if username_ch:
                text += f"   👤 @{username_ch}\n"
            text += "\n"
        text += "✅ **После подписки нажмите «ПРОВЕРИТЬ ПОДПИСКУ»**"
        
        bot.edit_message_text(text, chat_id, message_id, parse_mode="Markdown", reply_markup=markup)
        return False
    else:
        return True

@bot.callback_query_handler(func=lambda call: call.data.startswith("check_subs_"))
def check_subscriptions_callback(call):
    _, action_type, user_id_str = call.data.split("_", 2)
    user_id = int(user_id_str)
    
    if call.from_user.id != user_id:
        bot.answer_callback_query(call.id, "❌ Это не ваше действие!")
        return
    
    if user_id not in user_data:
        bot.answer_callback_query(call.id, "❌ Ошибка! Попробуйте снова.")
        return
    
    data = user_data[user_id]
    channels = data['channels']
    
    not_subscribed = check_subscriptions(user_id, channels)
    
    if not_subscribed:
        markup = get_subscribe_keyboard(not_subscribed, f"{action_type}_{user_id}")
        text = "❌ **ВЫ НЕ ПОДПИСАНЫ**\n\n📌 **Осталось подписаться:**\n\n"
        for ch_id, title, username_ch, invite_link in not_subscribed:
            text += f"🔹 **{title or 'Канал'}**\n"
            if username_ch:
                text += f"   👤 @{username_ch}\n"
            text += "\n"
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)
        bot.answer_callback_query(call.id, "❌ Подпишитесь на все каналы")
    else:
        bot.edit_message_text("✅ **ПОДПИСКА ПОДТВЕРЖДЕНА!**\n\nОбработка...", call.message.chat.id, call.message.message_id, parse_mode="Markdown")
        execute_action(user_id, call.message.chat.id, call.message.message_id, data['action_type'], data.get('action_data'))
        if user_id in user_data:
            del user_data[user_id]

def execute_action(user_id, chat_id, message_id, action_type, action_data=None):
    if action_type == "gift":
        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(
            InlineKeyboardButton("🐻 МИШКА", callback_data=f"select_gift_bear_{user_id}"),
            InlineKeyboardButton("❤️ СЕРДЦЕ", callback_data=f"select_gift_heart_{user_id}")
        )
        markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="back_to_menu"))
        bot.edit_message_text(
            "🎁 **ВЫБЕРИТЕ ПОДАРОК**\n\nВыберите один из подарков ниже:",
            chat_id, message_id, parse_mode="Markdown", reply_markup=markup
        )
    
    elif action_type == "probiv":
        bot.edit_message_text(
            "🔍 **НАЧИНАЮ ПРОБИВ...**\n\n"
            "⏳ Обработка запроса...\n"
            "📡 Поиск по базам данных...\n"
            "🔐 Расшифровка информации...\n\n"
            "✅ **ГОТОВО!**\n\n"
            "📱 Номер: +7***\n"
            "👤 Владелец: Иван ***\n"
            "📍 Регион: Россия\n"
            "📡 Оператор: МТС\n\n"
            "Для получения полных данных необходима подписка на спонсоров!",
            chat_id, message_id, parse_mode="Markdown"
        )
        # После пробива снова просим подписку на 4 рандом канала
        handle_action_with_subs(user_id, chat_id, message_id, "probiv_after", None)
    
    elif action_type == "probiv_after":
        bot.edit_message_text(
            "🔓 **ПОЛНЫЕ ДАННЫЕ ПРОБИВА**\n\n"
            "📱 Номер: +79123456789\n"
            "👤 Владелец: Иванов Иван Иванович\n"
            "📍 Адрес: г. Москва, ул. Примерная\n"
            "📧 Email: ivan@example.com\n"
            "🆔 Паспорт: **** ******\n"
            "💳 Карты: **** **** **** 1234\n"
            "📡 Соцсети: @ivan_ivanov\n\n"
            "⚠️ Данные предоставлены в ознакомительных целях!",
            chat_id, message_id, parse_mode="Markdown"
        )
    
    elif action_type == "snos":
        bot.edit_message_text(
            "🔮 **ВВЕДИТЕ ЮЗЕРНЕЙМ ЖЕРТВЫ**\n\n"
            "Пример: @username\n\n"
            "Отправьте юзернейм в чат:",
            chat_id, message_id, parse_mode="Markdown"
        )
        bot.register_next_step_handler_by_chat_id(chat_id, process_snos_target, user_id)
    
    elif action_type == "snos_after":
        target = action_data
        bot.edit_message_text(
            f"🔮 **СНОС АККАУНТА**\n\n"
            f"🎯 Цель: {target}\n\n"
            "⏳ Анализ аккаунта...\n"
            "🔍 Поиск уязвимостей...\n"
            "⚡ Выполнение...\n\n"
            "✅ **ГОТОВО!**\n\n"
            f"Аккаунт {target} успешно обработан.\n"
            f"⚠️ Результат: Доступ получен",
            chat_id, message_id, parse_mode="Markdown"
        )

def process_snos_target(message, user_id):
    target = message.text.strip()
    chat_id = message.chat.id
    message_id = message.message_id
    
    handle_action_with_subs(user_id, chat_id, message_id, "snos_after", target)

@bot.callback_query_handler(func=lambda call: call.data.startswith("select_gift_"))
def select_gift(call):
    _, gift, user_id_str = call.data.split("_")
    user_id = int(user_id_str)
    
    if call.from_user.id != user_id:
        bot.answer_callback_query(call.id, "❌ Это не ваше действие!")
        return
    
    gift_names = {"bear": "🐻 МИШКА", "heart": "❤️ СЕРДЦЕ"}
    gift_name = gift_names.get(gift, "Подарок")
    
    if handle_action_with_subs(user_id, call.message.chat.id, call.message.message_id, "gift_selected", gift_name):
        bot.edit_message_text(
            f"🎁 **ВЫ ПОЛУЧИЛИ ПОДАРОК: {gift_name}**\n\n"
            f"Спасибо за подписку! Ваш подарок уже в пути.\n"
            f"🎉 Поздравляем!",
            call.message.chat.id, call.message.message_id, parse_mode="Markdown"
        )

# ---------- ГЛАВНОЕ МЕНЮ ----------
def get_main_menu():
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("🔍 ПРО#ИВ", callback_data="probiv"),
        InlineKeyboardButton("🔮 СН#С", callback_data="snos"),
        InlineKeyboardButton("🎁 ПОЛУЧИТЬ ПОДАРОК", callback_data="get_gift")
    )
    
    # Добавляем онлайн кнопки из БД
    cursor.execute("SELECT button_text, button_callback, action_type FROM online_buttons")
    buttons = cursor.fetchall()
    for button_text, button_callback, action_type in buttons:
        markup.add(InlineKeyboardButton(button_text, callback_data=button_callback))
    
    return markup

@bot.message_handler(commands=['start'])
def start_command(message):
    user_id = message.from_user.id
    username = message.from_user.username
    first_name = message.from_user.first_name
    last_name = message.from_user.last_name
    
    update_user(user_id, username, first_name, last_name)
    add_stats(user_id, username, first_name, last_name, 'start_command')
    
    markup = get_main_menu()
    bot.reply_to(
        message,
        "🔮 **SWILL BOT**\n\n"
        "Выберите действие:\n\n"
        "• 🔍 ПРО#ИВ - пробив информации\n"
        "• 🔮 СН#С - снос аккаунта\n"
        "• 🎁 ПОЛУЧИТЬ ПОДАРОК - получить подарок\n\n"
        "⚠️ Для использования функций требуется подписка на спонсоров!",
        parse_mode="Markdown",
        reply_markup=markup
    )

@bot.callback_query_handler(func=lambda call: call.data == "probiv")
def probiv_action(call):
    user_id = call.from_user.id
    msg = bot.send_message(call.message.chat.id, "🔍 **ВВЕДИТЕ НОМЕР ТЕЛЕФОНА ДЛЯ ПРОБИВА:**\n\nПример: +79123456789")
    bot.register_next_step_handler(msg, process_probiv_number, user_id, call.message.chat.id, call.message.message_id)

def process_probiv_number(message, user_id, chat_id, message_id):
    number = message.text.strip()
    if handle_action_with_subs(user_id, chat_id, message_id, "probiv", number):
        bot.edit_message_text(
            "🔍 **НАЧИНАЮ ПРОБИВ...**\n\n"
            "⏳ Обработка запроса...\n"
            "📡 Поиск по базам данных...\n"
            "🔐 Расшифровка информации...\n\n"
            "✅ **ГОТОВО!**\n\n"
            f"📱 Номер: {number}\n"
            "👤 Владелец: Иван ***\n"
            "📍 Регион: Россия\n"
            "📡 Оператор: МТС\n\n"
            "Для получения полных данных необходима подписка на спонсоров!",
            chat_id, message_id, parse_mode="Markdown"
        )
        handle_action_with_subs(user_id, chat_id, message_id, "probiv_after", None)

@bot.callback_query_handler(func=lambda call: call.data == "snos")
def snos_action(call):
    user_id = call.from_user.id
    msg = bot.send_message(call.message.chat.id, "🔮 **ВВЕДИТЕ ЮЗЕРНЕЙМ ЖЕРТВЫ:**\n\nПример: @username")
    bot.register_next_step_handler(msg, process_snos_username, user_id, call.message.chat.id, call.message.message_id)

def process_snos_username(message, user_id, chat_id, message_id):
    target = message.text.strip()
    if handle_action_with_subs(user_id, chat_id, message_id, "snos", target):
        bot.edit_message_text(
            f"🔮 **СНОС АККАУНТА**\n\n"
            f"🎯 Цель: {target}\n\n"
            "⏳ Анализ аккаунта...\n"
            "🔍 Поиск уязвимостей...\n"
            "⚡ Выполнение...\n\n"
            "✅ **ГОТОВО!**",
            chat_id, message_id, parse_mode="Markdown"
        )

@bot.callback_query_handler(func=lambda call: call.data == "get_gift")
def get_gift_action(call):
    user_id = call.from_user.id
    handle_action_with_subs(user_id, call.message.chat.id, call.message.message_id, "gift", None)

@bot.callback_query_handler(func=lambda call: call.data == "back_to_menu")
def back_to_menu(call):
    markup = get_main_menu()
    bot.edit_message_text(
        "🔮 **ГЛАВНОЕ МЕНЮ**\n\nВыберите действие:",
        call.message.chat.id,
        call.message.message_id,
        parse_mode="Markdown",
        reply_markup=markup
    )

# ---------- АДМИН ПАНЕЛЬ ----------
@bot.message_handler(commands=['admin'])
def admin_command(message):
    user_id = message.from_user.id
    
    if user_id != OWNER_ID:
        bot.reply_to(message, "⛔ У вас нет доступа к админ-панели!")
        return
    
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(
        InlineKeyboardButton("📨 РАССЫЛКА В БОТЕ", callback_data="admin_broadcast_bot"),
        InlineKeyboardButton("📢 РАССЫЛКА В КАНАЛЫ", callback_data="admin_broadcast_channels"),
        InlineKeyboardButton("📊 СТАТИСТИКА", callback_data="admin_stats"),
        InlineKeyboardButton("🔘 УПРАВЛЕНИЕ КНОПКАМИ", callback_data="admin_buttons"),
        InlineKeyboardButton("📋 УПРАВЛЕНИЕ КАНАЛАМИ", callback_data="admin_channels"),
        InlineKeyboardButton("✅ ОДОБРИТЬ ОБЯЗ. ПОДПИСКИ", callback_data="admin_approve_channels"),
        InlineKeyboardButton("🔄 ПЕРЕЗАГРУЗИТЬ БОТА", callback_data="admin_restart")
    )
    bot.reply_to(message, "⚙️ **АДМИН ПАНЕЛЬ SWILL**\n\nУправление ботом:", parse_mode="Markdown", reply_markup=markup)

# ---------- РАССЫЛКА В БОТЕ ----------
@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_broadcast_bot")
def admin_broadcast_bot(call):
    msg = bot.send_message(OWNER_ID, "📨 **Введите текст для рассылки ВСЕМ ПОЛЬЗОВАТЕЛЯМ:**\n\n(Можно использовать Markdown)\n\nОтправьте `/cancel` для отмены.", parse_mode="Markdown")
    bot.register_next_step_handler(msg, process_bot_broadcast)

def process_bot_broadcast(message):
    if message.from_user.id != OWNER_ID:
        return
    
    if message.text == "/cancel":
        bot.send_message(OWNER_ID, "❌ Рассылка отменена.")
        return
    
    text = message.text
    
    cursor.execute("SELECT user_id FROM users")
    users = cursor.fetchall()
    
    if not users:
        bot.send_message(OWNER_ID, "❌ Нет пользователей для рассылки")
        return
    
    bot.send_message(OWNER_ID, f"⏳ Начинаю рассылку {len(users)} пользователям...")
    
    success = 0
    failed = 0
    
    for (user_id,) in users:
        try:
            bot.send_message(user_id, f"📨 **РАССЫЛКА ОТ АДМИНА**\n\n{text}", parse_mode="Markdown")
            success += 1
            time.sleep(0.05)
        except:
            failed += 1
    
    bot.send_message(OWNER_ID, f"✅ **РАССЫЛКА ЗАВЕРШЕНА!**\n\n📨 Отправлено: {success}\n❌ Ошибок: {failed}")
    add_stats(OWNER_ID, None, None, None, f"bot_broadcast_{success}")

# ---------- РАССЫЛКА В КАНАЛЫ С ВЫБОРОМ ----------
@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_broadcast_channels")
def admin_broadcast_channels(call):
    channels = get_all_channels()
    if not channels:
        bot.send_message(OWNER_ID, "❌ Нет добавленных каналов")
        return
    
    markup = InlineKeyboardMarkup(row_width=1)
    for ch_id, title, username, invite_link in channels:
        display = title if title else (f"@{username}" if username else ch_id[:15])
        markup.add(InlineKeyboardButton(f"📤 {display}", callback_data=f"select_broadcast_{ch_id}"))
    markup.add(InlineKeyboardButton("📢 ВСЕ КАНАЛЫ", callback_data="select_broadcast_all"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_panel_back"))
    
    bot.send_message(OWNER_ID, "📌 **Выберите каналы для рассылки:**\n\n(Можно выбрать несколько, нажимая на кнопки)\n\nПосле выбора нажмите «ГОТОВО»", parse_mode="Markdown", reply_markup=markup)

selected_broadcast_channels = {}

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data.startswith("select_broadcast_"))
def select_broadcast_channel(call):
    ch_id = call.data.replace("select_broadcast_", "")
    
    if ch_id not in selected_broadcast_channels:
        selected_broadcast_channels[ch_id] = True
        bot.answer_callback_query(call.id, "✅ Канал добавлен в рассылку")
    else:
        del selected_broadcast_channels[ch_id]
        bot.answer_callback_query(call.id, "❌ Канал удален из рассылки")
    
    # Обновляем кнопки
    channels = get_all_channels()
    markup = InlineKeyboardMarkup(row_width=1)
    for ch_id_item, title, username, invite_link in channels:
        display = title if title else (f"@{username}" if username else ch_id_item[:15])
        check = "✅ " if ch_id_item in selected_broadcast_channels else ""
        markup.add(InlineKeyboardButton(f"{check}{display}", callback_data=f"select_broadcast_{ch_id_item}"))
    markup.add(InlineKeyboardButton("📢 ВСЕ КАНАЛЫ", callback_data="select_broadcast_all"))
    markup.add(InlineKeyboardButton("✅ ГОТОВО", callback_data="broadcast_final"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_panel_back"))
    
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "select_broadcast_all")
def select_all_broadcast(call):
    channels = get_all_channels()
    for ch_id, _, _, _ in channels:
        selected_broadcast_channels[ch_id] = True
    bot.answer_callback_query(call.id, "✅ Выбраны все каналы")
    
    # Обновляем кнопки
    channels = get_all_channels()
    markup = InlineKeyboardMarkup(row_width=1)
    for ch_id_item, title, username, invite_link in channels:
        display = title if title else (f"@{username}" if username else ch_id_item[:15])
        markup.add(InlineKeyboardButton(f"✅ {display}", callback_data=f"select_broadcast_{ch_id_item}"))
    markup.add(InlineKeyboardButton("📢 ВСЕ КАНАЛЫ", callback_data="select_broadcast_all"))
    markup.add(InlineKeyboardButton("✅ ГОТОВО", callback_data="broadcast_final"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_panel_back"))
    
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "broadcast_final")
def broadcast_final(call):
    if not selected_broadcast_channels:
        bot.answer_callback_query(call.id, "❌ Не выбрано ни одного канала")
        return
    
    msg = bot.send_message(OWNER_ID, f"✏️ **Введите текст для рассылки в {len(selected_broadcast_channels)} канал(ов):**\n\nОтправьте `/cancel` для отмены.")
    bot.register_next_step_handler(msg, send_selected_broadcast)

def send_selected_broadcast(message):
    if message.from_user.id != OWNER_ID:
        return
    
    if message.text == "/cancel":
        bot.send_message(OWNER_ID, "❌ Рассылка отменена.")
        selected_broadcast_channels.clear()
        return
    
    text = message.text
    
    success = 0
    failed = 0
    failed_list = []
    
    for ch_id in selected_broadcast_channels:
        try:
            bot.send_message(ch_id, f"📢 {text}")
            success += 1
            time.sleep(0.3)
        except Exception as e:
            failed += 1
            failed_list.append(ch_id)
    
    bot.send_message(OWNER_ID, f"✅ **РАССЫЛКА ЗАВЕРШЕНА!**\n\n📨 Отправлено: {success}\n❌ Ошибок: {failed}")
    if failed_list:
        bot.send_message(OWNER_ID, f"❌ Не удалось отправить в каналы:\n{', '.join(failed_list[:5])}")
    
    selected_broadcast_channels.clear()

# ---------- УПРАВЛЕНИЕ КНОПКАМИ ----------
@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_buttons")
def admin_buttons_menu(call):
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(
        InlineKeyboardButton("➕ ДОБАВИТЬ КНОПКУ", callback_data="admin_add_button"),
        InlineKeyboardButton("🗑 УДАЛИТЬ КНОПКУ", callback_data="admin_remove_button"),
        InlineKeyboardButton("📋 СПИСОК КНОПОК", callback_data="admin_list_buttons"),
        InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_panel_back")
    )
    bot.edit_message_text("🔘 **УПРАВЛЕНИЕ ОНЛАЙН КНОПКАМИ**\n\nЗдесь вы можете добавлять/удалять кнопки в главном меню.", call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_add_button")
def admin_add_button_step1(call):
    msg = bot.send_message(OWNER_ID, "➕ **Введите текст кнопки:**\n\nПример: 🔥 НОВАЯ ФУНКЦИЯ\n\nОтправьте `/cancel` для отмены.")
    bot.register_next_step_handler(msg, admin_add_button_step2)

def admin_add_button_step2(message):
    if message.from_user.id != OWNER_ID:
        return
    
    if message.text == "/cancel":
        bot.send_message(OWNER_ID, "❌ Отменено.")
        return
    
    button_text = message.text.strip()
    user_data['temp_button_text'] = button_text
    
    msg = bot.send_message(OWNER_ID, "📝 **Введите текст действия при нажатии (callback_data):**\n\nПример: new_function\n\n(Будет отправлен пользователю)")
    bot.register_next_step_handler(msg, admin_add_button_step3)

def admin_add_button_step3(message):
    if message.from_user.id != OWNER_ID:
        return
    
    if message.text == "/cancel":
        bot.send_message(OWNER_ID, "❌ Отменено.")
        return
    
    button_callback = message.text.strip()
    button_text = user_data.get('temp_button_text', 'Кнопка')
    
    msg = bot.send_message(OWNER_ID, "💬 **Введите текст ответа бота при нажатии:**\n\n(Что увидит пользователь)\n\nОтправьте `/cancel` для отмены.")
    user_data['temp_button_callback'] = button_callback
    user_data['temp_button_text'] = button_text
    bot.register_next_step_handler(msg, admin_add_button_step4)

def admin_add_button_step4(message):
    if message.from_user.id != OWNER_ID:
        return
    
    if message.text == "/cancel":
        bot.send_message(OWNER_ID, "❌ Отменено.")
        return
    
    action_text = message.text.strip()
    button_text = user_data.get('temp_button_text')
    button_callback = user_data.get('temp_button_callback')
    
    cursor.execute(
        "INSERT INTO online_buttons (button_text, button_callback, action_type, created_by, created_date) VALUES (?, ?, ?, ?, ?)",
        (button_text, button_callback, "custom", OWNER_ID, int(time.time()))
    )
    conn.commit()
    
    bot.send_message(OWNER_ID, f"✅ **Кнопка добавлена!**\n\n📌 Текст: {button_text}\n🔗 Callback: {button_callback}\n💬 Ответ: {action_text[:50]}...")
    
    del user_data['temp_button_text']
    del user_data['temp_button_callback']

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_remove_button")
def admin_remove_button(call):
    cursor.execute("SELECT id, button_text FROM online_buttons")
    buttons = cursor.fetchall()
    
    if not buttons:
        bot.send_message(OWNER_ID, "❌ Нет кнопок для удаления")
        return
    
    markup = InlineKeyboardMarkup(row_width=1)
    for btn_id, button_text in buttons:
        markup.add(InlineKeyboardButton(f"🗑 {button_text}", callback_data=f"remove_btn_{btn_id}"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_buttons"))
    
    bot.send_message(OWNER_ID, "🔘 **Выберите кнопку для удаления:**", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data.startswith("remove_btn_"))
def execute_remove_button(call):
    btn_id = int(call.data.replace("remove_btn_", ""))
    cursor.execute("DELETE FROM online_buttons WHERE id = ?", (btn_id,))
    conn.commit()
    bot.answer_callback_query(call.id, "✅ Кнопка удалена")
    bot.send_message(OWNER_ID, "✅ Кнопка удалена!")

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_list_buttons")
def admin_list_buttons(call):
    cursor.execute("SELECT id, button_text, button_callback, created_date FROM online_buttons")
    buttons = cursor.fetchall()
    
    if not buttons:
        text = "🔘 **СПИСОК КНОПОК**\n\nНет добавленных кнопок"
    else:
        text = f"🔘 **СПИСОК КНОПОК ({len(buttons)})**\n\n"
        for btn_id, button_text, button_callback, created_date in buttons:
            text += f"📌 {button_text}\n"
            text += f"   🔗 Callback: `{button_callback}`\n"
            text += f"   📅 Добавлена: {datetime.fromtimestamp(created_date).strftime('%d.%m.%Y')}\n\n"
    
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_buttons"))
    bot.send_message(OWNER_ID, text, parse_mode="Markdown", reply_markup=markup)

# ---------- УПРАВЛЕНИЕ КАНАЛАМИ ----------
@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_channels")
def admin_channels_menu(call):
    channels = get_all_channels()
    
    if not channels:
        text = "📋 **КАНАЛЫ**\n\nНет добавленных каналов\n\nДобавьте бота в канал администратором — он появится автоматически"
    else:
        text = f"📋 **КАНАЛЫ ({len(channels)})**\n\n"
        for ch_id, title, username, invite_link in channels:
            text += f"🔹 **{title or 'Без названия'}**\n"
            if username:
                text += f"   👤 @{username}\n"
            text += f"   🆔 `{ch_id}`\n"
            if invite_link:
                text += f"   🔗 [Ссылка]({invite_link})\n"
            text += "\n"
    
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔗 ДОБАВИТЬ ССЫЛКУ", callback_data="admin_add_link"))
    markup.add(InlineKeyboardButton("🗑 УДАЛИТЬ КАНАЛ", callback_data="admin_remove_channel"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_panel_back"))
    
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="Markdown", disable_web_page_preview=True, reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_add_link")
def admin_add_link(call):
    channels = get_all_channels()
    if not channels:
        bot.send_message(OWNER_ID, "❌ Нет добавленных каналов")
        return
    
    markup = InlineKeyboardMarkup(row_width=1)
    for ch_id, title, username, invite_link in channels:
        display = title if title else (f"@{username}" if username else ch_id[:15])
        markup.add(InlineKeyboardButton(f"🔗 {display}", callback_data=f"link_channel_{ch_id}"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_channels"))
    
    bot.send_message(OWNER_ID, "📌 **Выберите канал для добавления ссылки:**", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data.startswith("link_channel_"))
def add_channel_link_step(call):
    ch_id = call.data.replace("link_channel_", "")
    msg = bot.send_message(OWNER_ID, f"🔗 **Введите ссылку-приглашение для канала:**\n\nID: `{ch_id}`\n\nПример: https://t.me/joinchat/xxxxxx")
    bot.register_next_step_handler(msg, save_channel_link, ch_id)

def save_channel_link(message, ch_id):
    if message.from_user.id != OWNER_ID:
        return
    
    link = message.text.strip()
    if not (link.startswith("https://t.me/") or link.startswith("http://t.me/")):
        bot.send_message(OWNER_ID, "❌ Неверная ссылка!")
        return
    
    if update_channel_link(ch_id, link):
        bot.send_message(OWNER_ID, f"✅ Ссылка сохранена!\n\n{link}")
    else:
        bot.send_message(OWNER_ID, "❌ Ошибка при сохранении")

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_remove_channel")
def admin_remove_channel(call):
    channels = get_all_channels()
    if not channels:
        bot.send_message(OWNER_ID, "📭 Нет каналов")
        return
    
    markup = InlineKeyboardMarkup(row_width=1)
    for ch_id, title, username, invite_link in channels:
        display = title if title else (f"@{username}" if username else ch_id[:15])
        markup.add(InlineKeyboardButton(f"❌ {display}", callback_data=f"remove_channel_{ch_id}"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_channels"))
    
    bot.send_message(OWNER_ID, "🗑 **Выберите канал для удаления:**", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data.startswith("remove_channel_"))
def execute_remove_channel(call):
    ch_id = call.data.replace("remove_channel_", "")
    if remove_channel(ch_id):
        bot.answer_callback_query(call.id, "✅ Канал удалён")
        bot.send_message(OWNER_ID, f"✅ Канал удалён")
    else:
        bot.answer_callback_query(call.id, "❌ Ошибка")

# ---------- ОДОБРЕНИЕ ОБЯЗАТЕЛЬНЫХ ПОДПИСОК ----------
@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_approve_channels")
def admin_approve_channels(call):
    channels = get_all_channels(required_only=False)
    
    if not channels:
        bot.send_message(OWNER_ID, "❌ Нет каналов")
        return
    
    text = "✅ **ОДОБРЕНИЕ ОБЯЗАТЕЛЬНЫХ ПОДПИСОК**\n\n"
    text += "Выберите каналы, которые будут обязательными для подписки:\n\n"
    
    markup = InlineKeyboardMarkup(row_width=1)
    for ch_id, title, username, invite_link in channels:
        cursor.execute("SELECT is_required FROM channels WHERE channel_id = ?", (ch_id,))
        is_required = cursor.fetchone()[0]
        status = "✅ " if is_required else "❌ "
        display = title if title else (f"@{username}" if username else ch_id[:15])
        markup.add(InlineKeyboardButton(f"{status}{display}", callback_data=f"toggle_required_{ch_id}"))
    
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_panel_back"))
    
    bot.send_message(OWNER_ID, text, parse_mode="Markdown", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data.startswith("toggle_required_"))
def toggle_required(call):
    ch_id = call.data.replace("toggle_required_", "")
    cursor.execute("SELECT is_required FROM channels WHERE channel_id = ?", (ch_id,))
    is_required = cursor.fetchone()[0]
    new_value = 0 if is_required else 1
    update_channel_required(ch_id, new_value)
    
    status = "добавлен в" if new_value else "удален из"
    bot.answer_callback_query(call.id, f"✅ Канал {status} обязательных!")
    
    # Обновляем список
    channels = get_all_channels(required_only=False)
    markup = InlineKeyboardMarkup(row_width=1)
    for ch_id_item, title, username, invite_link in channels:
        cursor.execute("SELECT is_required FROM channels WHERE channel_id = ?", (ch_id_item,))
        is_req = cursor.fetchone()[0]
        status_icon = "✅ " if is_req else "❌ "
        display = title if title else (f"@{username}" if username else ch_id_item[:15])
        markup.add(InlineKeyboardButton(f"{status_icon}{display}", callback_data=f"toggle_required_{ch_id_item}"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_panel_back"))
    
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=markup)

# ---------- СТАТИСТИКА ----------
@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_stats")
def admin_stats(call):
    stats = get_stats()
    
    text = "📊 **СТАТИСТИКА БОТА**\n\n"
    text += f"👥 **Всего пользователей:** {stats['total_users']}\n"
    text += f"📅 **Активных сегодня:** {stats['today_users']}\n"
    text += f"📌 **Каналов в боте:** {stats['total_channels']}\n"
    text += f"🔘 **Онлайн кнопок:** {stats['total_buttons']}\n"
    text += f"🤖 **Статус:** Работает\n"
    text += f"🕐 **Время:** {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}"
    
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔄 ОБНОВИТЬ", callback_data="admin_stats"))
    markup.add(InlineKeyboardButton("🔙 НАЗАД", callback_data="admin_panel_back"))
    
    bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)

# ---------- ПЕРЕЗАГРУЗКА ----------
@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_restart")
def admin_restart(call):
    bot.edit_message_text("🔄 **ПЕРЕЗАГРУЗКА БОТА...**", call.message.chat.id, call.message.message_id)
    
    def restart():
        time.sleep(2)
        os.execl(sys.executable, sys.executable, *sys.argv)
    
    threading.Thread(target=restart, daemon=True).start()

@bot.callback_query_handler(func=lambda call: call.from_user.id == OWNER_ID and call.data == "admin_panel_back")
def admin_panel_back(call):
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(
        InlineKeyboardButton("📨 РАССЫЛКА В БОТЕ", callback_data="admin_broadcast_bot"),
        InlineKeyboardButton("📢 РАССЫЛКА В КАНАЛЫ", callback_data="admin_broadcast_channels"),
        InlineKeyboardButton("📊 СТАТИСТИКА", callback_data="admin_stats"),
        InlineKeyboardButton("🔘 УПРАВЛЕНИЕ КНОПКАМИ", callback_data="admin_buttons"),
        InlineKeyboardButton("📋 УПРАВЛЕНИЕ КАНАЛАМИ", callback_data="admin_channels"),
        InlineKeyboardButton("✅ ОДОБРИТЬ ОБЯЗ. ПОДПИСКИ", callback_data="admin_approve_channels"),
        InlineKeyboardButton("🔄 ПЕРЕЗАГРУЗИТЬ БОТА", callback_data="admin_restart")
    )
    bot.edit_message_text("⚙️ **АДМИН ПАНЕЛЬ SWILL**\n\nУправление ботом:", call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)

# ---------- ОБРАБОТЧИК ДОБАВЛЕНИЯ БОТА В КАНАЛ ----------
@bot.my_chat_member_handler()
def on_bot_added_to_channel(message):
    new_status = message.new_chat_member.status
    old_status = message.old_chat_member.status
    
    if new_status in ["administrator", "member"] and old_status in ["left", "kicked"]:
        channel_id = str(message.chat.id)
        channel_title = message.chat.title or "Без названия"
        channel_username = message.chat.username
        
        add_channel_auto(channel_id, channel_title, channel_username, None, 0)
        
        notify = f"➕ **БОТ ДОБАВЛЕН В КАНАЛ**\n\n📌 {channel_title}"
        if channel_username:
            notify += f"\n🔗 @{channel_username}"
        notify += f"\n🆔 `{channel_id}`"
        notify += f"\n\n⚠️ Канал добавлен. Для включения в обязательные подписки - одобрите в админ-панели!"
        bot.send_message(OWNER_ID, notify, parse_mode="Markdown")

@bot.callback_query_handler(func=lambda call: call.data == "admin_panel_back")
def admin_panel_back(call):
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(
        InlineKeyboardButton("📨 РАССЫЛКА В БОТЕ", callback_data="admin_broadcast_bot"),
        InlineKeyboardButton("📢 РАССЫЛКА В КАНАЛЫ", callback_data="admin_broadcast_channels"),
        InlineKeyboardButton("📊 СТАТИСТИКА", callback_data="admin_stats"),
        InlineKeyboardButton("🔘 УПРАВЛЕНИЕ КНОПКАМИ", callback_data="admin_buttons"),
        InlineKeyboardButton("📋 УПРАВЛЕНИЕ КАНАЛАМИ", callback_data="admin_channels"),
        InlineKeyboardButton("✅ ОДОБРИТЬ ОБЯЗ. ПОДПИСКИ", callback_data="admin_approve_channels"),
        InlineKeyboardButton("🔄 ПЕРЕЗАГРУЗИТЬ БОТА", callback_data="admin_restart")
    )
    bot.edit_message_text("⚙️ **АДМИН ПАНЕЛЬ SWILL**\n\nУправление ботом:", call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)

# ---------- ЗАПУСК ----------
def start_bot():
    print("SWILL бот запущен")
    print("="*50)
    print(f"Владелец: {OWNER_ID}")
    print("Функции:")
    print("  - ПРО#ИВ и СН#С с подпиской на 4 рандом канала")
    print("  - ПОЛУЧИТЬ ПОДАРОК с выбором мишка/сердце")
    print("  - Рассылка в боте (100% работает)")
    print("  - Рассылка в каналы с выбором")
    print("  - Управление онлайн кнопками")
    print("  - Одобрение обязательных подписок")
    print("="*50)
    bot.infinity_polling()

if __name__ == "__main__":
    start_bot()