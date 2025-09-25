#!/usr/bin/env python3
"""
🚀 Универсальный скрипт запуска Telegram Shop Bot
Запускает Flask сервер и Telegram бота одновременно
"""

import os
import sys
import time
import threading
import signal
from pathlib import Path

# Добавляем текущую директорию в путь
sys.path.insert(0, str(Path(__file__).parent))

def check_requirements():
    """Проверка необходимых файлов и зависимостей"""
    print("🔍 Проверка требований...")
    
    # Проверяем .env файл
    if not os.path.exists('.env'):
        print("❌ Файл .env не найден!")
        print("📝 Создайте файл .env на основе env.example")
        return False
    
    # Проверяем credentials.json
    if not os.path.exists('credentials.json'):
        print("❌ Файл credentials.json не найден!")
        print("📝 Создайте Service Account ключ в Google Cloud Console")
        return False
    
    # Проверяем основные модули
    required_modules = {
        'flask': 'flask',
        'python-telegram-bot': 'telegram',
        'gspread': 'gspread', 
        'python-dotenv': 'dotenv'
    }
    missing_modules = []
    
    for display_name, import_name in required_modules.items():
        try:
            __import__(import_name)
        except ImportError:
            missing_modules.append(display_name)
    
    if missing_modules:
        print(f"❌ Отсутствуют модули: {', '.join(missing_modules)}")
        print("📦 Установите их командой: pip install " + " ".join(missing_modules))
        return False
    
    print("✅ Все требования выполнены!")
    return True

def start_flask_server():
    """Запуск Flask сервера"""
    try:
        print("🌐 Запуск Flask сервера...")
        from api.index import app
        
        # Настройки для разработки
        app.run(
            host='0.0.0.0',
            port=5000,
            debug=False,  # Отключаем debug для стабильности
            use_reloader=False,  # Отключаем автоперезагрузку
            threaded=True
        )
    except Exception as e:
        print(f"❌ Ошибка запуска Flask сервера: {e}")

def start_telegram_bot():
    """Запуск Telegram бота"""
    try:
        print("🤖 Запуск Telegram бота...")
        from bot import TelegramBot
        
        # Инициализация и запуск бота
        bot = TelegramBot()
        bot.run()
    except Exception as e:
        print(f"❌ Ошибка запуска Telegram бота: {e}")

def main():
    """Главная функция"""
    print("🚀 Запуск Telegram Shop Bot")
    print("=" * 50)
    
    # Проверяем требования
    if not check_requirements():
        print("\n❌ Не все требования выполнены. Запуск отменен.")
        return
    
    print("\n📋 Информация о сервисах:")
    print("🌐 Flask сервер: http://localhost:5000")
    print("👨‍💼 Админ-панель: http://localhost:5000/admin")
    print("🤖 Telegram бот: Активен")
    print("📊 Google Sheets: Интегрирован")
    print("=" * 50)
    
    # Создаем потоки для серверов
    flask_thread = threading.Thread(target=start_flask_server, daemon=True)
    bot_thread = threading.Thread(target=start_telegram_bot, daemon=True)
    
    try:
        # Запускаем потоки
        flask_thread.start()
        time.sleep(2)  # Даем время Flask серверу запуститься
        
        bot_thread.start()
        time.sleep(1)  # Даем время боту запуститься
        
        print("\n✅ Все сервисы запущены!")
        print("🌐 Flask сервер: http://localhost:5000")
        print("🤖 Telegram бот: Активен")
        print("📊 Google Sheets: Готов к записи заказов")
        print("\n" + "=" * 50)
        print("Нажмите Ctrl+C для остановки...")
        
        # Ждем завершения потоков
        while flask_thread.is_alive() and bot_thread.is_alive():
            time.sleep(1)
            
    except KeyboardInterrupt:
        print("\n\n🛑 Получен сигнал остановки...")
        print("⏳ Завершение работы...")
        
    except Exception as e:
        print(f"\n❌ Критическая ошибка: {e}")
        
    finally:
        print("✅ Приложение остановлено")

if __name__ == "__main__":
    main()
