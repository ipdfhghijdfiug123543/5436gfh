"""
Модуль для обработки ответов менеджера на корзины клиентов
"""
import os
import json
from typing import Dict, List
from datetime import datetime

try:
    from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.error import TelegramError
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False

class ManagerResponseHandler:
    def __init__(self):
        self.bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
        self.manager_bot_username = os.getenv('MANAGER_BOT_USERNAME', 'disfound')
        self.bot = None
        
        if TELEGRAM_AVAILABLE and self.bot_token:
            self.bot = Bot(token=self.bot_token)
    
    def send_manager_response(self, user_id: str, message: str, cart_data: Dict = None) -> bool:
        """Отправка ответа менеджера клиенту"""
        if not self.bot:
            print("Telegram бот не настроен для отправки ответов")
            return False
        
        try:
            # Формируем сообщение с ответом менеджеру
            response_text = f"""
💬 <b>Ответ от менеджера</b>

{message}

{f"🛒 <b>Ваша корзина:</b>\\n{self._format_cart_for_response(cart_data)}" if cart_data else ""}

📞 <b>Связаться с менеджером:</b> @{self.manager_bot_username}
            """.strip()
            
            # Создаем кнопки для взаимодействия
            from telegram import WebAppInfo
            keyboard = [
                [InlineKeyboardButton(
                    "🛍️ Открыть магазин",
                    web_app=WebAppInfo(url=os.getenv('WEB_APP_URL', 'https://your-app.vercel.app'))
                )],
                [InlineKeyboardButton(
                    "📞 Связаться с менеджером", 
                    url=f"https://t.me/{self.manager_bot_username}"
                )]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            # Отправляем сообщение клиенту
            self.bot.send_message(
                chat_id=user_id,
                text=response_text,
                parse_mode='HTML',
                reply_markup=reply_markup
            )
            
            print(f"Ответ менеджера отправлен клиенту {user_id}")
            return True
            
        except TelegramError as e:
            print(f"Ошибка отправки ответа менеджера: {e}")
            return False
    
    def _format_cart_for_response(self, cart_data: Dict) -> str:
        """Форматирование корзины для ответа"""
        if not cart_data or not cart_data.get('items'):
            return "Корзина пуста"
        
        items_text = ""
        total = 0
        
        for item in cart_data.get('items', []):
            item_total = item.get('price', 0) * item.get('quantity', 1)
            total += item_total
            items_text += f"• {item.get('name', 'Товар')} x{item.get('quantity', 1)} = {item_total}₽\\n"
        
        return f"{items_text}\\n💰 <b>Общая сумма:</b> {total}₽"
    
    def send_cart_confirmation(self, user_id: str, cart_data: Dict, discount_info: str = None) -> bool:
        """Отправка подтверждения корзины с возможными скидками"""
        if not self.bot:
            return False
        
        try:
            message = f"""
✅ <b>Ваша корзина принята!</b>

🛒 <b>Товары:</b>
{self._format_cart_for_response(cart_data)}

{f"🎯 <b>Специальное предложение:</b>\\n{discount_info}\\n" if discount_info else ""}

📞 <b>Менеджер свяжется с вами для уточнения деталей заказа</b>
            """.strip()
            
            keyboard = [
                [InlineKeyboardButton(
                    "📞 Связаться с менеджером", 
                    url=f"https://t.me/{self.manager_bot_username}"
                )]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            self.bot.send_message(
                chat_id=user_id,
                text=message,
                parse_mode='HTML',
                reply_markup=reply_markup
            )
            
            return True
            
        except TelegramError as e:
            print(f"Ошибка отправки подтверждения корзины: {e}")
            return False
