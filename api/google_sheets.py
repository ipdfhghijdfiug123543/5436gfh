"""
Модуль для работы с Google Sheets
"""
import os
import json
from datetime import datetime
from typing import Dict, List, Optional
from dotenv import load_dotenv

# Загружаем переменные окружения
load_dotenv()

try:
    import gspread
    from google.oauth2.service_account import Credentials
    GOOGLE_SHEETS_AVAILABLE = True
except ImportError:
    GOOGLE_SHEETS_AVAILABLE = False

class GoogleSheetsManager:
    def __init__(self):
        self.credentials = None
        self.client = None
        self.orders_sheet = None
        self.init_google_sheets()
    
    def init_google_sheets(self):
        """Инициализация Google Sheets API"""
        if not GOOGLE_SHEETS_AVAILABLE:
            print("Google Sheets библиотеки не установлены. Интеграция отключена.")
            return
            
        try:
            # Получаем учетные данные из переменных окружения
            credentials_json = os.getenv('GOOGLE_CREDENTIALS_JSON')
            if credentials_json:
                # Используем JSON из переменной окружения (для Vercel)
                credentials_data = json.loads(credentials_json)
            else:
                # Пытаемся использовать файл (для локальной разработки)
                credentials_path = os.getenv('GOOGLE_CREDENTIALS_PATH')
                if not credentials_path:
                    print("GOOGLE_CREDENTIALS_JSON и GOOGLE_CREDENTIALS_PATH не найдены. Google Sheets интеграция отключена.")
                    return
                
                # Читаем JSON файл с учетными данными
                with open(credentials_path, 'r', encoding='utf-8') as f:
                    credentials_data = json.load(f)
            
            # Настройка области доступа
            scope = [
                'https://www.googleapis.com/auth/spreadsheets',
                'https://www.googleapis.com/auth/drive'
            ]
            
            # Создаем учетные данные
            self.credentials = Credentials.from_service_account_info(
                credentials_data, scopes=scope
            )
            
            # Инициализация клиента
            self.client = gspread.authorize(self.credentials)
            
            # Получение или создание таблицы заказов
            spreadsheet_id = '1PPguiOVELj6yIhkdOGNK7cMJvw-ykmQva-WDU_cK5-g'
            if spreadsheet_id:
                try:
                    self.orders_sheet = self.client.open_by_key(spreadsheet_id).sheet1
                except:
                    print("Не удалось открыть таблицу по ID. Создаем новую...")
                    self.create_new_spreadsheet()
            else:
                self.create_new_spreadsheet()
                
        except Exception as e:
            print(f"Ошибка инициализации Google Sheets: {e}")
            self.client = None
    
    def create_new_spreadsheet(self):
        """Создание новой таблицы для заказов"""
        try:
            spreadsheet = self.client.create('Заказы магазина')
            self.orders_sheet = spreadsheet.sheet1
            
            # Настройка заголовков
            headers = [
                'ID заказа',
                'Дата заказа',
                'Имя клиента',
                'Telegram Username',
                'Телефон',
                'Адрес',
                'Сумма заказа',
                'Статус',
                'Товары',
                'Комментарий'
            ]
            
            self.orders_sheet.append_row(headers)
            
            # Настройка форматирования
            self.orders_sheet.format('A1:J1', {
                'backgroundColor': {'red': 0.2, 'green': 0.4, 'blue': 0.8},
                'textFormat': {'bold': True, 'foregroundColor': {'red': 1, 'green': 1, 'blue': 1}}
            })
            
            print(f"Создана новая таблица: {spreadsheet.url}")
            print(f"ID таблицы: {spreadsheet.id}")
            print("Сохраните ID таблицы в переменную окружения GOOGLE_SPREADSHEET_ID")
            
        except Exception as e:
            print(f"Ошибка создания таблицы: {e}")
    
    def add_order(self, order_data: Dict) -> bool:
        """Добавление заказа в Google Sheets"""
        if not self.orders_sheet:
            print("Google Sheets не инициализирован")
            return False
        
        try:
            # Формирование данных для записи
            items_text = self.format_order_items(order_data.get('items', []))
            
            row_data = [
                order_data.get('id', ''),
                datetime.now().strftime('%d.%m.%Y %H:%M'),
                order_data.get('user_name', ''),
                order_data.get('user_username', ''),
                order_data.get('user_phone', ''),
                order_data.get('user_address', ''),
                order_data.get('total_amount', 0),
                order_data.get('status', 'Новый'),
                items_text,
                order_data.get('comment', '')
            ]
            
            # Добавление строки
            self.orders_sheet.append_row(row_data)
            
            print(f"Заказ {order_data.get('id')} добавлен в Google Sheets")
            return True
            
        except Exception as e:
            print(f"Ошибка добавления заказа в Google Sheets: {e}")
            return False
    
    def format_order_items(self, items: List[Dict]) -> str:
        """Форматирование списка товаров для записи в таблицу"""
        if not items:
            return "Нет товаров"
        
        formatted_items = []
        for item in items:
            formatted_items.append(
                f"{item.get('name', 'Товар')} x{item.get('quantity', 1)} = {item.get('price', 0)}₽"
            )
        
        return "; ".join(formatted_items)
    
    def get_orders_summary(self, days: int = 30) -> Dict:
        """Получение сводки по заказам за последние N дней"""
        if not self.orders_sheet:
            return {'error': 'Google Sheets не инициализирован'}
        
        try:
            # Получение всех данных
            all_records = self.orders_sheet.get_all_records()
            
            # Фильтрация по дате
            cutoff_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            cutoff_date = cutoff_date.replace(day=cutoff_date.day - days)
            
            recent_orders = []
            total_amount = 0
            order_count = 0
            
            for record in all_records:
                try:
                    order_date = datetime.strptime(record.get('Дата заказа', ''), '%d.%m.%Y %H:%M')
                    if order_date >= cutoff_date:
                        recent_orders.append(record)
                        total_amount += float(record.get('Сумма заказа', 0))
                        order_count += 1
                except:
                    continue
            
            return {
                'period_days': days,
                'order_count': order_count,
                'total_amount': round(total_amount, 2),
                'average_order': round(total_amount / order_count, 2) if order_count > 0 else 0,
                'orders': recent_orders
            }
            
        except Exception as e:
            return {'error': f'Ошибка получения сводки: {e}'}
    
    def update_order_status(self, order_id: str, new_status: str) -> bool:
        """Обновление статуса заказа"""
        if not self.orders_sheet:
            return False
        
        try:
            # Поиск строки с заказом
            records = self.orders_sheet.get_all_records()
            for i, record in enumerate(records, start=2):  # Начинаем с 2, так как 1 строка - заголовки
                if str(record.get('ID заказа', '')) == str(order_id):
                    # Обновление статуса
                    self.orders_sheet.update_cell(i, 7, new_status)  # Колонка G - статус
                    return True
            
            return False
            
        except Exception as e:
            print(f"Ошибка обновления статуса заказа: {e}")
            return False
