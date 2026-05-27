import asyncio
import logging
import httpx
import time
import os
from typing import Dict
import google.generativeai as genai
from aiogram import Bot, Dispatcher, types, F
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import URLInputFile, FSInputFile
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest
from dotenv import load_dotenv

# ==================== КОНФИГУРАЦИЯ ====================
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", 5065435176))

GEMINI_KEYS = [
    os.getenv("GEMINI_KEY_1"),
    os.getenv("GEMINI_KEY_2"),
    os.getenv("GEMINI_KEY_3")
]
GEMINI_KEYS = [k for k in GEMINI_KEYS if k]

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_USER = "akobirovdamir0610-collab"
GITHUB_REPO = "library"
RAW_GITHUB_URL = f"https://raw.githubusercontent.com/{GITHUB_USER}/{GITHUB_REPO}/main/"
START_IMAGE_URL = RAW_GITHUB_URL + "banner.png"

# Файлы базы данных
USERS_FILE = "donish_users.txt"
LOG_FILE = "donish_downloads.txt"

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

user_data: Dict[int, dict] = {}
books_cache = None
last_cache_time = 0

# ==================== ЛОГИКА АДМИНКИ ====================
def log_user(user: types.User):
	info = f"{user.id} | {user.full_name} | @{user.username}\n"
	if not os.path.exists(USERS_FILE):
		with open(USERS_FILE, "w", encoding="utf-8") as f: f.write(info)
		return
	with open(USERS_FILE, "r", encoding="utf-8") as f:
		if str(user.id) in f.read(): return
	with open(USERS_FILE, "a", encoding="utf-8") as f:
		f.write(info)


def log_download(user: types.User, book_title: str):
	with open(LOG_FILE, "a", encoding="utf-8") as f:
		f.write(f"[{time.strftime('%Y-%m-%d %H:%M')}] {user.id} ({user.full_name}) -> {book_title}\n")


# ==================== GEMINI AI ====================
async def get_universal_ai_response(user_id: int, prompt: str) -> str:
	# Прямая инструкция: запрет политики и нецелевых тем
	system_instruction = ("Шумо Donish AI ҳастед. Танҳо ба саволҳои марбут ба илм, адабиёт ва маориф ҷавоб диҳед. "
						  "ҚОИДАҲОИ ҚАТЪӢ:\n"
						  "1. Дар бораи сиёсат (politics) умуман гап назанед ва ҷавоб надиҳед.\n"
						  "2. Ба саволҳое, ки ба лоиҳаи Donish ва таълим дахл надоранд, ҷавоб надиҳед.\n"
						  "3. ТАНҲО бо забони тоҷикӣ ҷавоб диҳед. Агар бо забони дигар пурсанд, бо тоҷикӣ гӯед, ки танҳо барои таълим ҳастед.\n"
						  "4. Агар савол дар бораи сиёсат ё мавзӯи ноҷо бошад, вежлибо гӯед: 'Ман танҳо барои кӯмак дар таълим сохта шудаам ва ба ин гуна саволҳо ҷавоб намедиҳам.'")

	models = ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-flash-latest"]
	for key in GEMINI_KEYS:
		try:
			genai.configure(api_key=key)
			for m in models:
				try:
					model = genai.GenerativeModel(model_name=m, system_instruction=system_instruction)
					response = await asyncio.to_thread(model.generate_content, prompt)
					if response and response.text: return response.text.strip()
				except:
					continue
		except:
			continue
	return "❌ Моделҳо дастрас нестанд. Баъдтар кӯшиш кунед."


# ==================== ЗАГРУЗКА КНИГ ====================
async def load_books():
	global books_cache, last_cache_time
	# Кеш на 5 минут
	if books_cache and (time.time() - last_cache_time < 300):
		return books_cache

	url = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/contents/books.json"
	headers = {"Authorization": f"token {GITHUB_TOKEN}"} if GITHUB_TOKEN else {}

	async with httpx.AsyncClient(timeout=15.0) as client:
		try:
			r = await client.get(url, headers=headers)
			r.raise_for_status()
			download_url = r.json()["download_url"]

			content = await client.get(download_url)
			books_cache = content.json()
			last_cache_time = time.time()
			return books_cache
		except Exception as e:
			logger.error(f"Ошибка загрузки книг: {e}")
			return books_cache or {"poets": []}


# ==================== КЛАВИАТУРЫ ====================
def get_main_menu():
	builder = InlineKeyboardBuilder()
	builder.row(types.InlineKeyboardButton(text="🧠 Оғози чат", callback_data="ask_ai"))
	builder.row(types.InlineKeyboardButton(text="📚 Китобхона", callback_data="open_lib"))
	builder.row(types.InlineKeyboardButton(text="👤 Профил", callback_data="my_profile"))
	return builder.as_markup()


def get_admin_kb():
	builder = InlineKeyboardBuilder()
	builder.row(types.InlineKeyboardButton(text="👥 Рӯйхати корбарон", callback_data="adm_u"))
	builder.row(types.InlineKeyboardButton(text="📥 Логи боргириҳо", callback_data="adm_d"))
	return builder.as_markup()


# ==================== ОБРАБОТЧИКИ ====================
dp = Dispatcher()


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
	log_user(message.from_user)
	user_id = message.from_user.id
	user_data[user_id] = {"chatting": False}

	welcome = ("✨ <b>Хуш омадед ба Donish AI!</b>\n\n"
			   "🤖 Ман ёвари ҳушманди шумо ҳастам.\n"
			   "Шумо метавонед бо ИИ чат кунед ё аз китобхона истифода баред.")
	try:
		await message.answer_photo(photo=START_IMAGE_URL, caption=welcome, reply_markup=get_main_menu())
	except:
		await message.answer(welcome, reply_markup=get_main_menu())


@dp.message(Command("admin"))
async def cmd_admin(message: types.Message):
	if message.from_user.id == ADMIN_ID:
		await message.answer("🛠 <b>Панели Админ</b>", reply_markup=get_admin_kb())


@dp.callback_query(F.data.startswith("adm_"))
async def admin_actions(callback: types.CallbackQuery):
	if callback.from_user.id != ADMIN_ID: return
	file = USERS_FILE if callback.data == "adm_u" else LOG_FILE
	if os.path.exists(file):
		await callback.message.answer_document(FSInputFile(file), caption="Ҳисоботи Donish")
	else:
		await callback.answer("Маълумот нест", show_alert=True)


@dp.callback_query(F.data == "back_to_menu")
async def back_to_menu(callback: types.CallbackQuery):
	user_data[callback.from_user.id]["chatting"] = False
	try:
		await callback.message.delete()
	except:
		pass
	await callback.message.answer("🌌 <b>Менюи асосӣ</b>", reply_markup=get_main_menu())


@dp.callback_query(F.data == "ask_ai")
async def start_chat(callback: types.CallbackQuery):
	user_data[callback.from_user.id]["chatting"] = True
	await callback.message.answer("🚀 <b>Чат фаъол шуд!</b>\nСавол нависед:", reply_markup=InlineKeyboardBuilder().row(
		types.InlineKeyboardButton(text="❌ Қатъи чат", callback_data="back_to_menu")).as_markup())
	await callback.answer()


@dp.message(F.text)
async def handle_ai_chat(message: types.Message):
	uid = message.from_user.id
	if not user_data.get(uid, {}).get("chatting"): return

	await message.bot.send_chat_action(message.chat.id, "typing")
	st = await message.answer("🧠...")
	ans = await get_universal_ai_response(uid, message.text)

	try:
		await st.edit_text(f"🤖 <b>Donish AI:</b>\n\n<blockquote>{ans}</blockquote>")
	except:
		await message.answer(f"🤖 <b>Donish AI:</b>\n\n{ans}")


@dp.callback_query(F.data == "open_lib")
async def open_lib(callback: types.CallbackQuery):
	data = await load_books()
	builder = InlineKeyboardBuilder()
	for p in data.get("poets", []):
		builder.row(types.InlineKeyboardButton(text=f"📖 {p['name']}", callback_data=f"poet_{p['id']}"))
	builder.row(types.InlineKeyboardButton(text="🏠 Меню", callback_data="back_to_menu"))

	await callback.message.answer("📚 <b>Китобхона</b>\nШоирро интихоб кунед:", reply_markup=builder.as_markup())
	await callback.message.delete()


@dp.callback_query(F.data.startswith("poet_"))
async def show_books(callback: types.CallbackQuery):
	pid = int(callback.data.split("_")[1])
	data = await load_books()
	poet = next(p for p in data["poets"] if p["id"] == pid)
	builder = InlineKeyboardBuilder()
	for b in poet["books"]:
		builder.row(types.InlineKeyboardButton(text=f"📕 {b['title']}", callback_data=f"book_{b['id']}"))
	builder.row(types.InlineKeyboardButton(text="⬅️ Бозгашт", callback_data="open_lib"))
	await callback.message.edit_text(f"📖 <b>{poet['name']}</b>", reply_markup=builder.as_markup())


@dp.callback_query(F.data.startswith("book_"))
async def book_info(callback: types.CallbackQuery):
	bid = int(callback.data.split("_")[1])
	data = await load_books()
	book = next(b for p in data["poets"] for b in p["books"] if b["id"] == bid)
	builder = InlineKeyboardBuilder()
	builder.row(types.InlineKeyboardButton(text="⬇️ Боргирии PDF", callback_data=f"dl_{bid}"))
	builder.row(types.InlineKeyboardButton(text="⬅️ Бозгашт", callback_data="open_lib"))
	await callback.message.edit_text(f"📕 <b>{book['title']}</b>\n\nБарои боргирӣ пахш кунед:",
									 reply_markup=builder.as_markup())


@dp.callback_query(F.data.startswith("dl_"))
async def dl_file(callback: types.CallbackQuery, bot: Bot):
	bid = int(callback.data.split("_")[1])
	data = await load_books()
	book = next(b for p in data["poets"] for b in p["books"] if b["id"] == bid)

	await callback.answer("⏳ Тайёр шуда истодааст...")
	log_download(callback.from_user, book["title"])

	file_url = RAW_GITHUB_URL + book["filename"]
	try:
		await bot.send_document(callback.message.chat.id, URLInputFile(file_url, filename=book["filename"]),
								caption=f"📚 {book['title']}")
	except:
		await callback.message.answer("❌ Хатогӣ! Боварӣ ҳосил кунед, ки файл дар GitHub ҳаст.")


@dp.callback_query(F.data == "my_profile")
async def profile(callback: types.CallbackQuery):
	await callback.message.answer(
		f"👤 <b>Профил</b>\n\nID: <code>{callback.from_user.id}</code>\nНом: {callback.from_user.full_name}")
	await callback.answer()


async def main():
	bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
	await bot.delete_webhook(drop_pending_updates=True)
	await dp.start_polling(bot)


if __name__ == "__main__":
	asyncio.run(main())