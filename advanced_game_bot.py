import os
import sqlite3
import random
import time
import asyncio
import logging
from threading import RLock
from typing import Optional, Tuple

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    CallbackQueryHandler,
    filters,
)

# ================= CONFIG =================
# BotFather token ko environment variable me rakho:
# Linux/Replit: export BOT_TOKEN="123:ABC"
BOT_TOKEN = os.getenv("BOT_TOKEN", "8840037649:AAEztL04pKxaZb0lLIjQ-u717WlgrUMaaIE")

# Apna Telegram user id yahan daalo
ADMINS = {7787618546}

FORCE_CHANNELS = [
    "@TSS_ints",
    "@GAlactic_fire_offi"
]

DB_FILE = "game.db"
START_COINS = 1000
DAILY_REWARD = 750
WORK_MIN = 80
WORK_MAX = 260
REVIVE_COST = 100
PROTECT_COST_PER_DAY = 500

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("gamebot")

# ================= DATABASE =================
conn = sqlite3.connect(DB_FILE, check_same_thread=False)
conn.row_factory = sqlite3.Row
cursor = conn.cursor()
db_lock = RLock()

with db_lock:
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        name TEXT,
        coins INTEGER DEFAULT 1000,
        dead INTEGER DEFAULT 0,
        revive_time INTEGER DEFAULT 0,
        protect_time INTEGER DEFAULT 0,
        banned INTEGER DEFAULT 0,
        last_daily INTEGER DEFAULT 0,
        last_work INTEGER DEFAULT 0,
        wins INTEGER DEFAULT 0,
        losses INTEGER DEFAULT 0
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS quiz (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT,
        answer TEXT,
        reward INTEGER,
        active INTEGER DEFAULT 1
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        action TEXT,
        amount INTEGER DEFAULT 0,
        created_at INTEGER
    )
    """)
    conn.commit()

# Safe migrations for old DB files
for col, default in [
    ("last_daily", "0"),
    ("last_work", "0"),
    ("wins", "0"),
    ("losses", "0"),
]:
    try:
        with db_lock:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col} INTEGER DEFAULT {default}")
            conn.commit()
    except sqlite3.OperationalError:
        pass

# ================= HELPERS =================
def now() -> int:
    return int(time.time())

def clean_name(user) -> str:
    return (user.first_name or user.username or str(user.id))[:40]

def create_user_obj(user) -> None:
    if not user:
        return
    create_user(user.id, clean_name(user))

def create_user(user_id: int, name: str = "Player") -> None:
    with db_lock:
        cursor.execute("SELECT user_id FROM users WHERE user_id=?", (user_id,))
        if cursor.fetchone() is None:
            cursor.execute(
                "INSERT INTO users (user_id, name, coins) VALUES (?, ?, ?)",
                (user_id, name, START_COINS),
            )
        else:
            cursor.execute("UPDATE users SET name=? WHERE user_id=?", (name, user_id))
        conn.commit()

def get_user(user_id: int) -> Optional[sqlite3.Row]:
    with db_lock:
        cursor.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
        return cursor.fetchone()

def log_action(user_id: int, action: str, amount: int = 0) -> None:
    with db_lock:
        cursor.execute(
            "INSERT INTO logs (user_id, action, amount, created_at) VALUES (?, ?, ?, ?)",
            (user_id, action, amount, now()),
        )
        conn.commit()

def add_coins(user_id: int, amount: int, action: str = "coins") -> None:
    create_user(user_id)
    with db_lock:
        cursor.execute(
            "UPDATE users SET coins = MAX(coins + ?, 0) WHERE user_id=?",
            (amount, user_id),
        )
        conn.commit()
    log_action(user_id, action, amount)

def set_dead(user_id: int, dead: int, revive_time: int = 0) -> None:
    with db_lock:
        cursor.execute(
            "UPDATE users SET dead=?, revive_time=? WHERE user_id=?",
            (dead, revive_time, user_id),
        )
        conn.commit()

def set_protect(user_id: int, protect_time: int) -> None:
    with db_lock:
        cursor.execute(
            "UPDATE users SET protect_time=? WHERE user_id=?",
            (protect_time, user_id),
        )
        conn.commit()

def add_result(user_id: int, win: bool) -> None:
    col = "wins" if win else "losses"
    with db_lock:
        cursor.execute(f"UPDATE users SET {col}={col}+1 WHERE user_id=?", (user_id,))
        conn.commit()

def auto_revive(user_id: int) -> None:
    user = get_user(user_id)
    if user and user["dead"] == 1 and now() >= user["revive_time"]:
        set_dead(user_id, 0, 0)

def is_protected(user_id: int) -> bool:
    user = get_user(user_id)
    return bool(user and now() < user["protect_time"])

def remaining(seconds_until: int) -> str:
    left = max(0, seconds_until - now())
    h, rem = divmod(left, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"

def parse_amount(text: str) -> Optional[int]:
    try:
        amount = int(text)
        if amount <= 0:
            return None
        return amount
    except Exception:
        return None

async def check_force_join(update, context):
    user_id = update.effective_user.id

    for channel in FORCE_CHANNELS:
        try:
            member = await context.bot.get_chat_member(
                channel,
                user_id
            )

            if member.status not in ["member", "administrator", "creator"]:
                raise Exception()

        except Exception:

            buttons = [
                [InlineKeyboardButton(
                    f"📢 Join Channel ",
                    url=f"https://t.me/{channel.replace('@', '')}"
                )]
                for channel in FORCE_CHANNELS
            ]

            await update.effective_message.reply_text(
                "❌ You must join all channels before using this bot.  Bot owner TSS. Bot devoloper @Kali_user_pr",
                reply_markup=InlineKeyboardMarkup(buttons)
            )

            return False

    return True
    
    async def check_force_join_callback(query, context):
    user_id = query.from_user.id

    for channel in FORCE_CHANNELS:
        try:
            member = await context.bot.get_chat_member(
                channel,
                user_id
            )

            if member.status not in [
                "member",
                "administrator",
                "creator"
            ]:
                return False

        except Exception:
            return False

    return True
    
def main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 Balance", callback_data="menu_bal"), InlineKeyboardButton("🏆 Top", callback_data="menu_top")],
        [InlineKeyboardButton("🎰 Slots", callback_data="menu_slots"), InlineKeyboardButton("🎲 Dice", callback_data="menu_dice")],
        [InlineKeyboardButton("✊ RPS", callback_data="rps_menu"), InlineKeyboardButton("📜 Help", callback_data="menu_help")],
    ])

def rps_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✊ Rock", callback_data="rps_rock"), InlineKeyboardButton("✋ Paper", callback_data="rps_paper"), InlineKeyboardButton("✌️ Scissors", callback_data="rps_scissors")],
        [InlineKeyboardButton("⬅️ Menu", callback_data="menu_home")],
    ])

def user_card(user: sqlite3.Row) -> str:
    auto_revive(user["user_id"])
    user = get_user(user["user_id"])
    status = "💀 Dead" if user["dead"] else "✅ Alive"
    shield = f"🛡 Protected: {remaining(user['protect_time'])}" if is_protected(user["user_id"]) else "🛡 Protection: Off"
    return (
        f"<b>👤 {user['name']}</b>\n"
        f"💰 <b>Coins:</b> {user['coins']}\n"
        f"{status}\n{shield}\n"
        f"🏅 Wins: {user['wins']} | ❌ Losses: {user['losses']}"
    )

async def ensure_player(update: Update) -> sqlite3.Row:
    user = update.effective_user
    create_user_obj(user)
    auto_revive(user.id)
    return get_user(user.id)

async def blocked_if_banned_or_dead(update: Update, allow_dead: bool = False) -> bool:
    user = await ensure_player(update)
    if user["banned"]:
        await update.message.reply_text("🚫 Aap banned ho.")
        return True
    if not allow_dead and user["dead"]:
        await update.message.reply_text(f"💀 Aap dead ho. Auto revive: {remaining(user['revive_time'])}")
        return True
    return False

# ================= COMMANDS =================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if not await check_force_join(update, context):
        return

    create_user_obj(update.effective_user)
    create_user_obj(update.effective_user)
    await update.message.reply_text(
        f"🎮 <b>Welcome {clean_name(update.effective_user)}!</b>\n\n"
        f"💰 Starting Coins: <b>{START_COINS}</b>\n"
        f"Buttons se quick games khelo ya /help dekho.",
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard(),
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "<b>🎮 Game Bot Commands</b>\n\n"
        "💰 /bal - balance\n"
        "🎁 /daily - daily reward\n"
        "🛠 /work - cooldown ke saath coins\n"
        "🤑 Reply karke /rob amount\n"
        "💸 Reply karke /pay amount\n"
        "☠️ Reply karke /kill\n"
        "❤️ Reply karke /revive\n"
        "🛡 /d days - protection buy\n"
        "🏆 /top - leaderboard\n\n"
        "<b>Mini Games</b>\n"
        "🎰 /slots amount\n"
        "🎲 /dice amount\n"
        "🪙 /coinflip heads amount OR /coinflip tails amount\n"
        "✊ /rps - buttons se rock paper scissors\n"
        "🔢 /guess number amount  (1-10)\n\n"
        "<b>Admin</b>\n"
        "/quiz question|answer|reward, /addcoins, /removecoins, /broadcast"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=main_keyboard())

async def bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = await ensure_player(update)
    await update.message.reply_text(user_card(user), parse_mode=ParseMode.HTML, reply_markup=main_keyboard())

async def daily(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = await ensure_player(update)
    if user["banned"]:
        return
    cooldown = 24 * 3600
    if now() - user["last_daily"] < cooldown:
        await update.message.reply_text(f"⏳ Daily reward baad me milega: {remaining(user['last_daily'] + cooldown)}")
        return
    with db_lock:
        cursor.execute("UPDATE users SET last_daily=? WHERE user_id=?", (now(), user["user_id"]))
        conn.commit()
    add_coins(user["user_id"], DAILY_REWARD, "daily")
    await update.message.reply_text(f"🎁 Daily reward claimed! +{DAILY_REWARD} coins")

async def work(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await blocked_if_banned_or_dead(update):
        return
    user = get_user(update.effective_user.id)
    cooldown = 10 * 60
    if now() - user["last_work"] < cooldown:
        await update.message.reply_text(f"⏳ Thoda rest karo: {remaining(user['last_work'] + cooldown)}")
        return
    earned = random.randint(WORK_MIN, WORK_MAX)
    jobs = ["pizza deliver ki", "coding task complete ki", "shop me help ki", "treasure box mila", "taxi ride complete ki"]
    with db_lock:
        cursor.execute("UPDATE users SET last_work=? WHERE user_id=?", (now(), user["user_id"]))
        conn.commit()
    add_coins(user["user_id"], earned, "work")
    await update.message.reply_text(f"🛠 Aapne {random.choice(jobs)} aur <b>{earned}</b> coins kamaye!", parse_mode=ParseMode.HTML)

# ================= ECONOMY =================
async def rob(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await blocked_if_banned_or_dead(update):
        return
    if not update.message.reply_to_message:
        await update.message.reply_text("🤑 Jisko rob karna hai uske message par reply karke likho: <code>/rob 100</code>", parse_mode=ParseMode.HTML)
        return
    if len(context.args) != 1:
        await update.message.reply_text("Usage: <code>/rob amount</code>", parse_mode=ParseMode.HTML)
        return
    amount = parse_amount(context.args[0])
    if not amount:
        await update.message.reply_text("❌ Amount positive number hona chahiye.")
        return
    robber = update.effective_user
    target = update.message.reply_to_message.from_user
    if not target or target.is_bot:
        await update.message.reply_text("🤖 Bot ko rob nahi kar sakte.")
        return
    if robber.id == target.id:
        await update.message.reply_text("😅 Khud ko rob nahi kar sakte.")
        return
    create_user_obj(target)
    auto_revive(target.id)
    robber_data = get_user(robber.id)
    target_data = get_user(target.id)
    if target_data["dead"]:
        await update.message.reply_text("💀 Ye user already dead hai.")
        return
    if is_protected(target.id):
        await update.message.reply_text("🛡 Target protected hai.")
        return
    if robber_data["coins"] < max(50, amount // 2):
        await update.message.reply_text("💸 Rob try ke liye bhi thode coins chahiye.")
        return
    if target_data["coins"] < amount:
        await update.message.reply_text("❌ Target ke paas itne coins nahi hain.")
        return
    chance = random.randint(1, 100)
    if chance <= 58:
        add_coins(target.id, -amount, "robbed")
        add_coins(robber.id, amount, "rob_win")
        add_result(robber.id, True)
        await update.message.reply_text(f"🤑 <b>Rob Successful!</b>\n👤 Target: {clean_name(target)}\n💰 Stolen: <b>{amount}</b>", parse_mode=ParseMode.HTML)
    else:
        fine = max(1, amount // 2)
        add_coins(robber.id, -fine, "rob_fail")
        add_result(robber.id, False)
        await update.message.reply_text(f"🚔 <b>Police ne pakad liya!</b>\n💸 Fine: <b>{fine}</b>", parse_mode=ParseMode.HTML)

async def pay(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await blocked_if_banned_or_dead(update, allow_dead=True):
        return
    if not update.message.reply_to_message:
        await update.message.reply_text("💸 Jisko coins bhejne hain uske message par reply karke likho: <code>/pay 100</code>", parse_mode=ParseMode.HTML)
        return
    if len(context.args) != 1:
        await update.message.reply_text("Usage: <code>/pay amount</code>", parse_mode=ParseMode.HTML)
        return
    amount = parse_amount(context.args[0])
    if not amount:
        await update.message.reply_text("❌ Amount positive number hona chahiye.")
        return
    sender = update.effective_user
    target = update.message.reply_to_message.from_user
    if not target or target.is_bot or sender.id == target.id:
        await update.message.reply_text("❌ Is user ko pay nahi kar sakte.")
        return
    create_user_obj(target)
    sender_data = get_user(sender.id)
    if sender_data["coins"] < amount:
        await update.message.reply_text("💸 Aapke paas itne coins nahi hain.")
        return
    add_coins(sender.id, -amount, "pay_sent")
    add_coins(target.id, amount, "pay_received")
    await update.message.reply_text(f"✅ {clean_name(target)} ko <b>{amount}</b> coins bhej diye.", parse_mode=ParseMode.HTML)

async def kill(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await blocked_if_banned_or_dead(update):
        return
    if not update.message.reply_to_message:
        await update.message.reply_text("☠️ Target ke message par reply karke <code>/kill</code> likho.", parse_mode=ParseMode.HTML)
        return
    killer = update.effective_user
    target = update.message.reply_to_message.from_user
    if not target or target.is_bot or killer.id == target.id:
        await update.message.reply_text("❌ Invalid target.")
        return
    create_user_obj(target)
    auto_revive(target.id)
    target_data = get_user(target.id)
    if target_data["dead"]:
        await update.message.reply_text("💀 User already dead hai.")
        return
    if is_protected(target.id):
        await update.message.reply_text("🛡 Target protected hai.")
        return
    cost = 150
    killer_data = get_user(killer.id)
    if killer_data["coins"] < cost:
        await update.message.reply_text(f"💸 Kill try ke liye {cost} coins chahiye.")
        return
    add_coins(killer.id, -cost, "kill_cost")
    if random.randint(1, 100) <= 48:
        revive_time = now() + 600
        set_dead(target.id, 1, revive_time)
        add_result(killer.id, True)
        await update.message.reply_text(f"☠️ <b>{clean_name(target)} killed!</b>\n⏳ Revive: 10 minutes", parse_mode=ParseMode.HTML)
    else:
        add_result(killer.id, False)
        await update.message.reply_text("❌ Kill failed! Cost gaya, target bach gaya.")

async def revive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await ensure_player(update)
    if not update.message.reply_to_message:
        await update.message.reply_text("❤️ Dead user ke message par reply karke <code>/revive</code> likho.", parse_mode=ParseMode.HTML)
        return
    reviver = update.effective_user
    target = update.message.reply_to_message.from_user
    if not target or target.is_bot:
        return
    create_user_obj(target)
    reviver_data = get_user(reviver.id)
    target_data = get_user(target.id)
    if not target_data["dead"]:
        await update.message.reply_text("✅ User already alive hai.")
        return
    if reviver_data["coins"] < REVIVE_COST:
        await update.message.reply_text(f"💸 Need {REVIVE_COST} coins.")
        return
    add_coins(reviver.id, -REVIVE_COST, "revive_cost")
    set_dead(target.id, 0, 0)
    await update.message.reply_text(f"❤️ <b>{clean_name(target)} revived!</b>", parse_mode=ParseMode.HTML)

async def protect(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await blocked_if_banned_or_dead(update, allow_dead=True):
        return
    if len(context.args) != 1:
        await update.message.reply_text("Usage: <code>/d 1</code>  (1 day protection)", parse_mode=ParseMode.HTML)
        return
    days = parse_amount(context.args[0])
    if not days or days > 30:
        await update.message.reply_text("❌ Days 1 se 30 ke beech hone chahiye.")
        return
    user = get_user(update.effective_user.id)
    cost = days * PROTECT_COST_PER_DAY
    if user["coins"] < cost:
        await update.message.reply_text(f"💸 Need {cost} coins.")
        return
    add_coins(user["user_id"], -cost, "protect")
    base = max(now(), user["protect_time"])
    set_protect(user["user_id"], base + days * 86400)
    await update.message.reply_text(f"🛡 Protection enabled/extended for <b>{days}</b> day(s).", parse_mode=ParseMode.HTML)

async def top(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with db_lock:
        cursor.execute("SELECT name, coins, wins FROM users WHERE banned=0 ORDER BY coins DESC LIMIT 10")
        users = cursor.fetchall()
    text = "🏆 <b>TOP PLAYERS</b>\n\n"
    for i, user in enumerate(users, 1):
        medal = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
        text += f"{medal} <b>{user['name']}</b> — {user['coins']} coins | 🏅 {user['wins']}\n"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=main_keyboard())

# ================= GAMES =================
async def slots(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await blocked_if_banned_or_dead(update):
        return
    if len(context.args) != 1:
        await update.message.reply_text("🎰 Usage: <code>/slots 100</code>", parse_mode=ParseMode.HTML)
        return
    bet = parse_amount(context.args[0])
    user = get_user(update.effective_user.id)
    if not bet or user["coins"] < bet:
        await update.message.reply_text("💸 Valid bet do. Aapke paas enough coins hone chahiye.")
        return
    icons = ["🍒", "🍋", "🍇", "🔔", "⭐", "7️⃣"]
    roll = [random.choice(icons) for _ in range(3)]
    add_coins(user["user_id"], -bet, "slots_bet")
    if len(set(roll)) == 1:
        win = bet * 5
        add_coins(user["user_id"], win, "slots_win")
        add_result(user["user_id"], True)
        result = f"🎉 JACKPOT! +{win}"
    elif len(set(roll)) == 2:
        win = bet * 2
        add_coins(user["user_id"], win, "slots_small_win")
        add_result(user["user_id"], True)
        result = f"✅ Nice! +{win}"
    else:
        add_result(user["user_id"], False)
        result = f"❌ Lost {bet}"
    await update.message.reply_text(f"🎰 <b>SLOTS</b>\n\n[ {' | '.join(roll)} ]\n\n{result}", parse_mode=ParseMode.HTML)

async def dice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await blocked_if_banned_or_dead(update):
        return
    if len(context.args) != 1:
        await update.message.reply_text("🎲 Usage: <code>/dice 100</code>\n4,5,6 aaye to win.", parse_mode=ParseMode.HTML)
        return
    bet = parse_amount(context.args[0])
    user = get_user(update.effective_user.id)
    if not bet or user["coins"] < bet:
        await update.message.reply_text("💸 Valid bet do. Enough coins chahiye.")
        return
    roll = random.randint(1, 6)
    add_coins(user["user_id"], -bet, "dice_bet")
    if roll >= 4:
        win = bet * 2
        add_coins(user["user_id"], win, "dice_win")
        add_result(user["user_id"], True)
        text = f"🎲 Dice: <b>{roll}</b>\n🎉 You won +{win}!"
    else:
        add_result(user["user_id"], False)
        text = f"🎲 Dice: <b>{roll}</b>\n❌ Lost {bet}."
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)

async def coinflip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await blocked_if_banned_or_dead(update):
        return
    if len(context.args) != 2:
        await update.message.reply_text("🪙 Usage: <code>/coinflip heads 100</code> ya <code>/coinflip tails 100</code>", parse_mode=ParseMode.HTML)
        return
    choice = context.args[0].lower()
    if choice not in {"heads", "tails", "head", "tail"}:
        await update.message.reply_text("❌ Choice heads/tails honi chahiye.")
        return
    choice = "heads" if choice.startswith("head") else "tails"
    bet = parse_amount(context.args[1])
    user = get_user(update.effective_user.id)
    if not bet or user["coins"] < bet:
        await update.message.reply_text("💸 Valid bet do. Enough coins chahiye.")
        return
    result = random.choice(["heads", "tails"])
    add_coins(user["user_id"], -bet, "coinflip_bet")
    if result == choice:
        win = bet * 2
        add_coins(user["user_id"], win, "coinflip_win")
        add_result(user["user_id"], True)
        msg = f"🪙 Result: <b>{result}</b>\n🎉 You won +{win}!"
    else:
        add_result(user["user_id"], False)
        msg = f"🪙 Result: <b>{result}</b>\n❌ Lost {bet}."
    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)

async def guess(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await blocked_if_banned_or_dead(update):
        return
    if len(context.args) != 2:
        await update.message.reply_text("🔢 Usage: <code>/guess number amount</code>  Example: <code>/guess 7 100</code>", parse_mode=ParseMode.HTML)
        return
    num = parse_amount(context.args[0])
    bet = parse_amount(context.args[1])
    user = get_user(update.effective_user.id)
    if not num or num > 10:
        await update.message.reply_text("❌ Number 1 se 10 ke beech choose karo.")
        return
    if not bet or user["coins"] < bet:
        await update.message.reply_text("💸 Valid bet do. Enough coins chahiye.")
        return
    secret = random.randint(1, 10)
    add_coins(user["user_id"], -bet, "guess_bet")
    if num == secret:
        win = bet * 8
        add_coins(user["user_id"], win, "guess_win")
        add_result(user["user_id"], True)
        msg = f"🔢 Secret: <b>{secret}</b>\n🎉 Perfect guess! +{win}"
    else:
        add_result(user["user_id"], False)
        msg = f"🔢 Secret: <b>{secret}</b>\n❌ Lost {bet}."
    await update.message.reply_text(msg, parse_mode=ParseMode.HTML)

async def rps(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await ensure_player(update)
    await update.message.reply_text("✊ <b>Rock Paper Scissors</b>\nChoose one:", parse_mode=ParseMode.HTML, reply_markup=rps_keyboard())

# ================= QUIZ & ADMIN =================
async def quiz(update: Update, context: ContextTypes.DEFAULT_TYPE):
    admin = update.effective_user
    if admin.id not in ADMINS:
        return
    text = update.message.text.replace("/quiz", "", 1).strip()
    try:
        question, answer, reward = [x.strip() for x in text.split("|")]
        reward = int(reward)
        if reward <= 0:
            raise ValueError
    except Exception:
        await update.message.reply_text("Format:\n<code>/quiz question|answer|reward</code>", parse_mode=ParseMode.HTML)
        return
    with db_lock:
        cursor.execute("DELETE FROM quiz")
        cursor.execute(
            "INSERT INTO quiz (question, answer, reward) VALUES (?, ?, ?)",
            (question, answer.lower(), reward),
        )
        conn.commit()
    await update.message.reply_text(f"❓ <b>QUIZ TIME</b>\n\n{question}\n\n🏆 Reward: {reward}", parse_mode=ParseMode.HTML)

async def answer_checker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    create_user_obj(user)
    msg = (update.message.text or "").strip().lower()
    with db_lock:
        cursor.execute("SELECT * FROM quiz WHERE active=1 LIMIT 1")
        q = cursor.fetchone()
    if not q:
        return
    if msg == q["answer"].lower():
        add_coins(user.id, q["reward"], "quiz_win")
        add_result(user.id, True)
        with db_lock:
            cursor.execute("DELETE FROM quiz")
            conn.commit()
        await update.message.reply_text(f"🎉 <b>{clean_name(user)} won the quiz!</b>\n💰 Reward: {q['reward']}", parse_mode=ParseMode.HTML)

async def addcoins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMINS:
        return
    if not update.message.reply_to_message or len(context.args) != 1:
        await update.message.reply_text("Reply user with <code>/addcoins amount</code>", parse_mode=ParseMode.HTML)
        return
    amount = parse_amount(context.args[0])
    if not amount:
        return
    target = update.message.reply_to_message.from_user
    create_user_obj(target)
    add_coins(target.id, amount, "admin_add")
    await update.message.reply_text(f"✅ Added {amount} coins to {clean_name(target)}")

async def removecoins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMINS:
        return
    if not update.message.reply_to_message or len(context.args) != 1:
        await update.message.reply_text("Reply user with <code>/removecoins amount</code>", parse_mode=ParseMode.HTML)
        return
    amount = parse_amount(context.args[0])
    if not amount:
        return
    target = update.message.reply_to_message.from_user
    create_user_obj(target)
    add_coins(target.id, -amount, "admin_remove")
    await update.message.reply_text(f"✅ Removed {amount} coins from {clean_name(target)}")

async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMINS:
        return
    msg = update.message.text.replace("/broadcast", "", 1).strip()
    if not msg:
        await update.message.reply_text("Usage: /broadcast message")
        return
    with db_lock:
        cursor.execute("SELECT user_id FROM users WHERE banned=0")
        users = cursor.fetchall()
    success = 0
    for row in users:
        try:
            await context.bot.send_message(chat_id=row["user_id"], text=f"📢 <b>ADMIN MESSAGE</b>\n\n{msg}", parse_mode=ParseMode.HTML)
            success += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await update.message.reply_text(f"✅ Sent to {success} users")

# ================= CALLBACKS =================
async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    elif data == "verify_join":

    if await check_force_join_callback(query, context):
        await query.message.edit_text(
            "✅ Verification Successful!\n\nNow you can use the bot."
        )
    else:
        await query.answer(
            "❌ Join all required channels first!",
            show_alert=True
        )
    create_user_obj(query.from_user)
    user = get_user(query.from_user.id)
    data = query.data
    if data == "menu_home":
        await query.edit_message_text("🎮 <b>Main Menu</b>", parse_mode=ParseMode.HTML, reply_markup=main_keyboard())
    elif data == "menu_bal":
        await query.edit_message_text(user_card(user), parse_mode=ParseMode.HTML, reply_markup=main_keyboard())
    elif data == "menu_top":
        with db_lock:
            cursor.execute("SELECT name, coins FROM users WHERE banned=0 ORDER BY coins DESC LIMIT 5")
            rows = cursor.fetchall()
        text = "🏆 <b>Top 5</b>\n\n" + "".join([f"{i}. {r['name']} — {r['coins']}\n" for i, r in enumerate(rows, 1)])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=main_keyboard())
    elif data == "menu_help":
        await query.edit_message_text("📜 Commands ke liye /help use karo. Quick games buttons se start karo.", reply_markup=main_keyboard())
    elif data == "menu_slots":
        await query.edit_message_text("🎰 Slots khelne ke liye: <code>/slots 100</code>", parse_mode=ParseMode.HTML, reply_markup=main_keyboard())
    elif data == "menu_dice":
        await query.edit_message_text("🎲 Dice khelne ke liye: <code>/dice 100</code>", parse_mode=ParseMode.HTML, reply_markup=main_keyboard())
    elif data == "rps_menu":
        await query.edit_message_text("✊ <b>Rock Paper Scissors</b>\nChoose one:", parse_mode=ParseMode.HTML, reply_markup=rps_keyboard())
    elif data.startswith("rps_"):
        if user["dead"]:
            await query.edit_message_text("💀 Dead user game nahi khel sakta.", reply_markup=main_keyboard())
            return
        player = data.split("_", 1)[1]
        bot = random.choice(["rock", "paper", "scissors"])
        beats = {"rock": "scissors", "paper": "rock", "scissors": "paper"}
        pretty = {"rock": "✊ Rock", "paper": "✋ Paper", "scissors": "✌️ Scissors"}
        if player == bot:
            result = "🤝 Draw!"
        elif beats[player] == bot:
            add_coins(user["user_id"], 120, "rps_win")
            add_result(user["user_id"], True)
            result = "🎉 You won +120 coins!"
        else:
            add_coins(user["user_id"], -80, "rps_loss")
            add_result(user["user_id"], False)
            result = "❌ You lost 80 coins."
        await query.edit_message_text(
            f"✊ <b>RPS Result</b>\n\nYou: {pretty[player]}\nBot: {pretty[bot]}\n\n{result}",
            parse_mode=ParseMode.HTML,
            reply_markup=rps_keyboard(),
        )

# ================= ERRORS & MAIN =================
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.exception("Telegram error", exc_info=context.error)
    try:
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text("⚠️ Kuch error aaya, command dobara try karo.")
    except Exception:
        pass

def main():
    if not BOT_TOKEN or BOT_TOKEN == "PASTE_YOUR_NEW_TOKEN_HERE":
        raise RuntimeError("BOT_TOKEN environment variable set karo. Old leaked token use mat karo.")
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    commands = [
        ("start", start), ("help", help_cmd), ("bal", bal), ("daily", daily), ("work", work),
        ("rob", rob), ("pay", pay), ("get", pay), ("kill", kill), ("revive", revive), ("d", protect), ("top", top),
        ("slots", slots), ("dice", dice), ("coinflip", coinflip), ("guess", guess), ("rps", rps),
        ("quiz", quiz), ("addcoins", addcoins), ("removecoins", removecoins), ("broadcast", broadcast),
    ]
    for name, func in commands:
        app.add_handler(CommandHandler(name, func))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, answer_checker))
    app.add_error_handler(error_handler)
    print("🎮 Advanced game bot running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()

