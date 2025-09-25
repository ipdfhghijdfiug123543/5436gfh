#!/usr/bin/env python3
"""
Отдельный скрипт для запуска Telegram бота
"""
import os
import asyncio
import logging
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.ext import Application, CommandHandler, ContextTypes

# Загружаем переменные окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

class TelegramBot:
    def __init__(self):
        self.bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
        self.web_app_url = os.getenv('WEB_APP_URL')
        self.manager_bot_username = os.getenv('MANAGER_BOT_USERNAME')
        self.application = None
        
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Обработчик команды /start"""
        user = update.effective_user
        
        # Создаем кнопку для открытия mini-app
        keyboard = [
            [InlineKeyboardButton(
                "🛍️ Открыть магазин",
                web_app=WebAppInfo(url=self.web_app_url)
            )],
            [InlineKeyboardButton("📞 Связаться с менеджером", url=f"https://t.me/{self.manager_bot_username}")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        welcome_text = f"""
👋 Привет, {user.first_name}!

Добро пожаловать в <b>OUTFITTED</b> - магазин идентичных реплик люксовых брендов 1:1 и оригинальной парфюмерии.

🌐 <b>Мы в социальных сетях:</b>
• <a href="https://t.me/outfitted_shop">📱 Telegram</a>
• <a href="https://vk.com/outfitted_shop">📘 VK</a>
• <a href="https://www.instagram.com/outfitted_shop?igsh=d2czNDF1dGhmZXVn&utm_source=qr">📷 Instagram</a>
• <a href="https://youtube.com/@outfitted_shop?si=Tx00EpkegHjV8XnH">📺 YouTube</a>

🌍 <b>Сайт:</b> <a href="https://outfitted.ru">outfitted.ru</a> (в разработке)

📋 <b>Полезная информация:</b>
• <a href="https://t.me/outfitted_shop/1785">ℹ️ О нас</a>
• <a href="https://t.me/outfitted_shop/1842">⭐ Почему нас выбирают</a>
• <a href="https://t.me/outfitted_shop/1841">❓ Это оригинал?</a>
• <a href="https://telegra.ph/Lyudi-perestayut-verit-v-roskosh---i-pokupayut-repliki-08-04">📰 Почему реплики - новая норма</a>
• <a href="https://t.me/outfitted_shop/1843">🔄 Политика возврата</a>
• <a href="https://t.me/outfitted_shop/1844">📦 Как заказать</a>
• <a href="https://t.me/outfitted_shop/2264">🌸 Оригинальный парфюм</a>

🛍️ <b>В нашем магазине вы можете:</b>
• Просматривать каталог товаров
• Добавлять товары в корзину
• Оформлять заказы самостоятельно
• Отправлять корзину менеджеру для обсуждения
• Получать персональные скидки

💡 <b>Новое:</b> Теперь вы можете отправить корзину менеджеру и получить персональную консультацию!

Нажмите кнопку ниже, чтобы открыть магазин:
        """.strip()
        
        await update.message.reply_text(
            welcome_text,
            reply_markup=reply_markup,
            parse_mode='HTML'
        )
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Обработчик команды /help"""
        help_text = """
🆘 <b>Помощь</b>

<b>Основные команды:</b>
/start - Начать работу с ботом
/help - Показать это сообщение
/shop - Открыть магазин
/cart - Управление корзиной

<b>Как пользоваться:</b>
1. Нажмите "🛍️ Открыть магазин"
2. Выберите категорию товаров
3. Добавьте товары в корзину
4. Выберите действие:
   • Оформить заказ самостоятельно
   • Отправить корзину менеджеру для обсуждения

<b>💡 Преимущества отправки корзины менеджеру:</b>
• Персональные скидки
• Консультация по товарам
• Индивидуальные условия доставки
• Помощь в выборе

<b>Поддержка:</b>
Если у вас есть вопросы, обратитесь к менеджеру:
@{manager_bot_username}
        """.strip().format(manager_bot_username=self.manager_bot_username)
        
        await update.message.reply_text(help_text, parse_mode='HTML')
    
    async def shop_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Обработчик команды /shop"""
        keyboard = [
            [InlineKeyboardButton(
                "🛍️ Открыть магазин",
                web_app=WebAppInfo(url=self.web_app_url)
            )]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "🛍️ Нажмите кнопку ниже, чтобы открыть магазин:",
            reply_markup=reply_markup
        )
    
    async def cart_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Обработчик команды /cart - отправка корзины менеджеру"""
        keyboard = [
            [InlineKeyboardButton(
                "🛒 Открыть корзину",
                web_app=WebAppInfo(url=f"{self.web_app_url}#cart")
            )],
            [InlineKeyboardButton("📞 Связаться с менеджером", url=f"https://t.me/{self.manager_bot_username}")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        cart_text = """
🛒 <b>Управление корзиной</b>

<b>Как отправить корзину менеджеру:</b>
1. Нажмите "🛒 Открыть корзину" 
2. Добавьте товары в корзину (если еще не добавили)
3. Нажмите "📤 Отправить менеджеру"
4. Менеджер получит вашу корзину и свяжется с вами

💡 <b>Преимущества:</b>
• Персональные скидки
• Консультация по товарам  
• Индивидуальные условия доставки
• Помощь в выборе

<b>Альтернативно:</b> Свяжитесь с менеджером напрямую
        """.strip()
        
        await update.message.reply_text(
            cart_text,
            reply_markup=reply_markup,
            parse_mode='HTML'
        )
    
    async def error_handler(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Обработчик ошибок"""
        logger.error(f"Exception while handling an update: {context.error}")
    
    def run(self):
        """Запуск бота"""
        if not self.bot_token:
            logger.error("TELEGRAM_BOT_TOKEN не найден в переменных окружения")
            return
        
        # Создаем приложение
        self.application = Application.builder().token(self.bot_token).build()
        
        # Добавляем обработчики команд
        self.application.add_handler(CommandHandler("start", self.start))
        self.application.add_handler(CommandHandler("help", self.help_command))
        self.application.add_handler(CommandHandler("shop", self.shop_command))
        self.application.add_handler(CommandHandler("cart", self.cart_command))
        
        # Добавляем обработчик ошибок
        self.application.add_error_handler(self.error_handler)
        
        # Запускаем бота
        logger.info("Запуск Telegram бота...")
        self.application.run_polling()

if __name__ == '__main__':
    bot = TelegramBot()
    bot.run()
