"""
Модуль для отправки уведомлений админам
"""
import os
import json
from typing import Dict, List
from datetime import datetime

try:
    from telegram import Bot
    from telegram.error import TelegramError
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False

class NotificationManager:
    def __init__(self):
        self.bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
        self.admin_chat_id = os.getenv('ADMIN_CHAT_ID')
        self.manager_bot_username = os.getenv('MANAGER_BOT_USERNAME', 'disfound')
        self.bot = None
        
        if TELEGRAM_AVAILABLE and self.bot_token:
            self.bot = Bot(token=self.bot_token)
    
    def send_order_notification(self, order_data: Dict) -> bool:
        """Отправка уведомления о новом заказе админу"""
        if not self.bot or not self.admin_chat_id:
            print("Telegram бот не настроен для отправки уведомлений")
            return False
        
        try:
            # Формируем сообщение о заказе
            message = self.format_order_message(order_data)
            
            # Отправляем сообщение админу (с поддержкой async бота)
            try:
                # Попытка асинхронного вызова, если метод возвращает корутину
                from inspect import iscoroutine
                result = self.bot.send_message(
                    chat_id=self.admin_chat_id,
                    text=message,
                    parse_mode='HTML'
                )
                if iscoroutine(result):
                    # Ленивая import вспомогательной функции
                    from api.index import run_async  # type: ignore
                    run_async(result)
            except TypeError:
                # Старый синхронный клиент
                self.bot.send_message(
                    chat_id=self.admin_chat_id,
                    text=message,
                    parse_mode='HTML'
                )
            
            print(f"Уведомление о заказе {order_data.get('id')} отправлено админу")
            return True
            
        except TelegramError as e:
            print(f"Ошибка отправки уведомления: {e}")
            return False
    
    def format_order_message(self, order_data: Dict) -> str:
        """Форматирование сообщения о заказе"""
        items_text = ""
        for item in order_data.get('items', []):
            items_text += f"• {item.get('name', 'Товар')} x{item.get('quantity', 1)} = {item.get('price', 0)}₽\\n"
        
        message = f"""
🛒 <b>Новый заказ #{order_data.get('id')}</b>

👤 <b>Клиент:</b> {order_data.get('user_name', 'Не указано')}
📞 <b>Телефон:</b> {order_data.get('user_phone', 'Не указан')}
📍 <b>Адрес:</b> {order_data.get('user_address', 'Не указан')}

🛍️ <b>Товары:</b>
{items_text}

💰 <b>Сумма заказа:</b> {order_data.get('total_amount', 0)}₽
📅 <b>Дата:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}

🔗 <b>Связаться с менеджером:</b> @{self.manager_bot_username}
        """.strip()
        
        return message
    
    def send_cart_to_manager(self, cart_data: Dict, user_info: Dict) -> bool:
        """Отправка корзины менеджеру"""
        if not self.bot or not self.admin_chat_id:
            print("Telegram бот не настроен для отправки корзины")
            return False
        
        try:
            # Формируем сообщение с корзиной
            message = self.format_cart_message(cart_data, user_info)
            
            # Создаем кнопки для взаимодействия с менеджером
            from telegram import InlineKeyboardButton, InlineKeyboardMarkup
            
            keyboard = [
                [InlineKeyboardButton(
                    "💬 Перейти к менеджеру", 
                    url=f"https://t.me/{self.manager_bot_username}"
                )],
                [InlineKeyboardButton(
                    "📞 Связаться с клиентом", 
                    url=f"https://t.me/{user_info.get('user_username', 'unknown')}"
                )]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            # Отправляем сообщение админу (с поддержкой async бота)
            try:
                from inspect import iscoroutine
                result = self.bot.send_message(
                    chat_id=self.admin_chat_id,
                    text=message,
                    parse_mode='HTML',
                    reply_markup=reply_markup
                )
                if iscoroutine(result):
                    from api.index import run_async  # type: ignore
                    run_async(result)
            except TypeError:
                self.bot.send_message(
                    chat_id=self.admin_chat_id,
                    text=message,
                    parse_mode='HTML',
                    reply_markup=reply_markup
                )
            
            print("Корзина отправлена менеджеру")
            return True
            
        except TelegramError as e:
            print(f"Ошибка отправки корзины менеджеру: {e}")
            return False
    
    def format_cart_message(self, cart_data: Dict, user_info: Dict) -> str:
        """Форматирование сообщения с корзиной"""
        items_text = ""
        total = 0
        
        for item in cart_data.get('items', []):
            item_total = item.get('price', 0) * item.get('quantity', 1)
            total += item_total
            items_text += f"• {item.get('name', 'Товар')} x{item.get('quantity', 1)} = {item_total}₽\\n"
        
        # Получаем username клиента
        username = user_info.get('user_username', '')
        if username and not username.startswith('@'):
            username = '@' + username
        
        message = f"""
🛒 <b>Новая корзина от клиента</b>

👤 <b>Клиент:</b> {user_info.get('user_name', 'Не указано')}
🆔 <b>ID:</b> {user_info.get('user_id', 'Не указан')}
📱 <b>Username:</b> {username or 'Не указан'}

🛍️ <b>Товары в корзине:</b>
{items_text}

💰 <b>Общая сумма:</b> {total}₽
📅 <b>Дата:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}

💬 <b>Клиент хочет связаться с менеджером для обсуждения заказа</b>
        """.strip()
        
        return message
    
    def send_discount_notification(self, discount_data: Dict) -> bool:
        """Отправка уведомления о новой скидке"""
        if not self.bot or not self.admin_chat_id:
            print("Telegram бот не настроен для отправки уведомлений о скидках")
            return False
        
        try:
            message = f"""
🎯 <b>Новая скидка активирована!</b>

📝 <b>Название:</b> {discount_data.get('name', 'Скидка')}
💰 <b>Размер:</b> {discount_data.get('value', 0)}{'%' if discount_data.get('type') == 'percent' else '₽'}
💵 <b>Мин. сумма заказа:</b> {discount_data.get('min_order', 0)}₽
🔄 <b>Лимит использований:</b> {discount_data.get('max_uses', 'Без ограничений')}

📅 <b>Дата активации:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}
            """.strip()
            
            try:
                from inspect import iscoroutine
                result = self.bot.send_message(
                    chat_id=self.admin_chat_id,
                    text=message,
                    parse_mode='HTML'
                )
                if iscoroutine(result):
                    from api.index import run_async  # type: ignore
                    run_async(result)
            except TypeError:
                self.bot.send_message(
                    chat_id=self.admin_chat_id,
                    text=message,
                    parse_mode='HTML'
                )
            
            print("Уведомление о скидке отправлено")
            return True
            
        except TelegramError as e:
            print(f"Ошибка отправки уведомления о скидке: {e}")
            return False
