import asyncio
import logging
import sqlite3
import aiohttp
import os
import sys
import warnings
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import ReplyKeyboardBuilder
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.types import FSInputFile

warnings.filterwarnings("ignore", category=DeprecationWarning)

if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

API_TOKEN = '8595925071:AAFn24V7n3bJdNKbotbG9ySgxf_LZrBMhQE'
ADMIN_ID = 1499588586

QUIZ_DATA = [
    {
        "type": "text",
        "question": "Фамилия космонавта, изображенного на фото?",
        "image": "gagarin.jpg",
        "correct_answers": ["гагарин"]
    },
    {
        "type": "text",
        "question": "Когда был совершен первый полет в космос? Напишите год",
        "image": "fly.jpg",
        "correct_answers": ["1961"]
    },
    {

        "type": "buttons",
        "question": "Первый человек, который вышел в открытый космос.",
        "image": "spaceopener.jpg",
        "options": ["Леонов", "Терешкова", "Нил Армстронг", "Титов"],
        "correct_answers": ["Леонов"]
    }
]


logging.basicConfig(level=logging.INFO)


def init_db():
    conn = sqlite3.connect('quiz_results.db')
    cursor = conn.cursor()
    cursor.execute(
        'CREATE TABLE IF NOT EXISTS results (id INTEGER PRIMARY KEY AUTOINCREMENT, team_name TEXT, score INTEGER)')
    conn.commit()
    conn.close()


def is_team_exists(team_name):
    conn = sqlite3.connect('quiz_results.db')
    cursor = conn.cursor()
    cursor.execute('SELECT 1 FROM results WHERE team_name = ?', (team_name,))
    exists = cursor.fetchone()
    conn.close()
    return exists is not None


def save_result(team, score):
    conn = sqlite3.connect('quiz_results.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO results (team_name, score) VALUES (?, ?)', (team, score))
    conn.commit()
    conn.close()


def get_results():
    conn = sqlite3.connect('quiz_results.db')
    cursor = conn.cursor()
    cursor.execute('SELECT team_name, score FROM results ORDER BY score DESC')
    res = cursor.fetchall()
    conn.close()
    return res


def clear_sql_db():
    conn = sqlite3.connect('quiz_results.db')
    cursor = conn.cursor()
    cursor.execute('DELETE FROM results')
    conn.commit()
    conn.close()


def get_restart_kb():
    builder = ReplyKeyboardBuilder()
    builder.button(text="🔄 Пройти квиз заново")
    return builder.as_markup(resize_keyboard=True)


class QuizStates(StatesGroup):
    team_name = State()
    asking_questions = State()


dp = Dispatcher()


@dp.message(Command("results"))
async def show_results(message: types.Message):
    if message.from_user.id != ADMIN_ID: return
    rows = get_results()
    if not rows:
        await message.answer("База пуста.")
        return
    text = "🏆 **Таблица лидеров:**\n\n" + "\n".join([f"{i}. {t} — {s} б." for i, (t, s) in enumerate(rows, 1)])
    await message.answer(text, parse_mode="Markdown")


@dp.message(Command("clear_db"))
async def reset_db(message: types.Message):
    if message.from_user.id != ADMIN_ID: return
    clear_sql_db()
    await message.answer("❌ База очищена.")


@dp.message(Command("start"))
@dp.message(F.text == "🔄 Пройти квиз заново")
async def start_handler(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("Привет! Введите название вашей команды:", reply_markup=types.ReplyKeyboardRemove())
    await state.set_state(QuizStates.team_name)


@dp.message(QuizStates.team_name)
async def team_name_handler(message: types.Message, state: FSMContext):
    team_input = message.text.strip()
    if is_team_exists(team_input):
        await message.answer("⚠️ Команда с таким названием уже участвовала. Пожалуйста, введите другое название:")
        return

    await state.update_data(team=team_input, score=0, current_q=0)
    await message.answer(f"Команда '{team_input}' принята!")
    await send_next_question(message, state)


async def send_next_question(message: types.Message, state: FSMContext):
    data = await state.get_data()
    q_idx = data['current_q']

    if q_idx < len(QUIZ_DATA):
        q = QUIZ_DATA[q_idx]
        text = f"❓ Вопрос {q_idx + 1}: {q['question']}"

        if q["type"] == "buttons":
            builder = ReplyKeyboardBuilder()
            for opt in q["options"]: builder.button(text=opt)
            builder.adjust(2)
            markup = builder.as_markup(resize_keyboard=True)
        else:
            markup = types.ReplyKeyboardRemove()

        if q['image'] and os.path.exists(q['image']):
            await message.answer_photo(FSInputFile(q['image']), caption=text, reply_markup=markup)
        else:
            await message.answer(text, reply_markup=markup)
        await state.set_state(QuizStates.asking_questions)
    else:
        save_result(data['team'], data['score'])
        await message.answer("✅ Квиз завершен! Ваш результат сохранен.", reply_markup=types.ReplyKeyboardRemove())
        await message.answer("Хотите попробовать еще раз?", reply_markup=get_restart_kb())
        await message.bot.send_message(ADMIN_ID, f"🏁 {data['team']} завершила свой квиз: {data['score']}/{len(QUIZ_DATA)}")
        await state.clear()


@dp.message(QuizStates.asking_questions)
async def answer_handler(message: types.Message, state: FSMContext):
    data = await state.get_data()
    q = QUIZ_DATA[data['current_q']]
    user_ans = message.text.strip().lower()
    corrects = [a.lower() for a in q['correct_answers']]
    if user_ans in corrects:
        await state.update_data(score=data['score'] + 1)
    await state.update_data(current_q=data['current_q'] + 1)
    await send_next_question(message, state)


async def main():
    init_db()
    connector = aiohttp.TCPConnector(ssl=False)
    session = AiohttpSession()
    session._connector = connector
    bot = Bot(token=API_TOKEN, session=session)
    await bot.delete_webhook(drop_pending_updates=True)
    print("Бот запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
