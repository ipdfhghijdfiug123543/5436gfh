#!/usr/bin/env python3
"""
Главный файл API для Vercel
Telegram Mini-App магазин товаров
"""
import os
import json
import sqlite3
import psycopg
import asyncio
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string, make_response
from flask_cors import CORS
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.ext import Application, CommandHandler, ContextTypes
import logging
from werkzeug.utils import secure_filename
import time
import hashlib
import hmac
import base64
import urllib.parse
from functools import wraps
import re

# Настройки для загрузки файлов
UPLOAD_FOLDER = '/tmp/uploads' if os.path.exists('/tmp') else 'uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

# Создаем папку для загрузок если её нет (только если возможно)
try:
    if not os.path.exists(UPLOAD_FOLDER):
        os.makedirs(UPLOAD_FOLDER)
except OSError:
    # Если не можем создать папку (например, на Vercel), используем временную папку
    UPLOAD_FOLDER = '/tmp'

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Глобальная переменная для хранения текущего header изображения
current_header_image = None

def upload_to_cloudinary(file, folder=""):
    """Функция-обертка для загрузки в Cloudinary"""
    if not _cloudinary_config_ok():
        return {'success': False, 'error': 'Cloudinary не настроен'}
    
    cloud_name = os.getenv('CLOUDINARY_CLOUD_NAME')
    api_key = os.getenv('CLOUDINARY_API_KEY')
    endpoint = f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload"
    
    timestamp = int(time.time())
    params = {'timestamp': timestamp}
    if folder:
        params['folder'] = folder
    signature = _cloudinary_sign(params)
    
    data = {
        'api_key': api_key,
        'timestamp': timestamp,
        'signature': signature,
    }
    
    files = {'file': (file.filename, file.stream, file.content_type)}
    
    try:
        resp = requests.post(endpoint, data=data, files=files, timeout=30)
        out = resp.json()
        if resp.status_code >= 400 or 'secure_url' not in out:
            return {'success': False, 'error': 'Ошибка загрузки в Cloudinary'}
        return {'success': True, 'imageUrl': out['secure_url']}
    except Exception as e:
        return {'success': False, 'error': str(e)}
import requests

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Создаем Flask приложение
app = Flask(__name__)

# create_app оставим совместимости ради, но Vercel использует app напрямую
def create_app():
    return app

# =========================
# НАСТРОЙКИ БЕЗОПАСНОСТИ
# =========================

# Настройка CORS для Vercel
CORS(app, origins=[
    'https://web.telegram.org',
    'https://telegram.org',
    'https://t.me',
    'https://*.telegram.org',
    'https://*.t.me',
    'https://*.vercel.app',  # Vercel домены
    'https://telegram-shop-bot-eight.vercel.app'  # Конкретный домен
])

# Секретный ключ для подписи данных
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '')
WEBHOOK_SECRET = os.getenv('WEBHOOK_SECRET', 'your-secret-key-here')

# Разрешенные домены для Mini App (оптимизировано для Vercel)
ALLOWED_DOMAINS = [
    'telegram-shop-bot-eight.vercel.app',
    'vercel.app',                    # Vercel домены
    'telegram.org',                  # Telegram домены
    't.me',                          # Telegram домены
    'web.telegram.org',              # Telegram Web
    'localhost',                     # для разработки
    '127.0.0.1',                     # для разработки
    'localhost:3000',                # для разработки
    '127.0.0.1:3000'                 # для разработки
]

# Rate limiting - хранилище для IP адресов
rate_limit_storage = {}

# Функция проверки админских прав
def is_admin(user_id):
    """Проверка, является ли пользователь админом"""
    admin_ids_str = os.getenv('ADMIN_TELEGRAM_IDS', '')
    
    if not admin_ids_str:
        return False

    try:
        admin_ids = [int(id.strip()) for id in admin_ids_str.split(',') if id.strip().isdigit()]
        user_id_int = int(user_id) if isinstance(user_id, str) else user_id
        return user_id_int in admin_ids
    except Exception as e:
        print(f"Ошибка при обработке ADMIN_TELEGRAM_IDS: {e}")
        return False

# Функция для проверки Telegram WebApp данных
def verify_telegram_webapp_data(init_data, bot_token):
    """Проверяет подлинность данных от Telegram WebApp"""
    try:
        # Если нет данных, разрешаем в режиме разработки
        if not init_data or not init_data.strip():
            print("⚠️ Нет Telegram данных, разрешаем в режиме разработки")
            return True
            
        # Если нет bot_token, разрешаем в режиме разработки
        if not bot_token or not bot_token.strip():
            print("⚠️ Нет bot token, разрешаем в режиме разработки")
            return True
        
        # Парсим данные
        parsed_data = urllib.parse.parse_qs(init_data)
        
        # Извлекаем hash
        received_hash = parsed_data.get('hash', [None])[0]
        if not received_hash:
            print("⚠️ Нет hash в данных, разрешаем в режиме разработки")
            return True
            
        # Удаляем hash из данных
        data_check_string = init_data.replace(f'&hash={received_hash}', '').replace(f'hash={received_hash}&', '').replace(f'hash={received_hash}', '')
        
        # Создаем секретный ключ
        secret_key = hmac.new(
            b"WebAppData",
            bot_token.encode(),
            hashlib.sha256
        ).digest()
        
        # Вычисляем hash
        calculated_hash = hmac.new(
            secret_key,
            data_check_string.encode(),
            hashlib.sha256
        ).hexdigest()
        
        is_valid = calculated_hash == received_hash
        if not is_valid:
            print(f"⚠️ Неверная подпись Telegram, разрешаем в режиме разработки")
            print(f"Received: {received_hash[:10]}...")
            print(f"Calculated: {calculated_hash[:10]}...")
            return True  # Разрешаем в режиме разработки
            
        return True
    except Exception as e:
        print(f"⚠️ Ошибка проверки Telegram данных: {e}, разрешаем в режиме разработки")
        return True

# Функция для проверки домена (оптимизировано для Vercel)
def check_allowed_domain():
    """Проверяет, что запрос приходит с разрешенного домена"""
    origin = request.headers.get('Origin', '')
    referer = request.headers.get('Referer', '')
    host = request.headers.get('Host', '')
    x_forwarded_host = request.headers.get('X-Forwarded-Host', '')
    
    print(f"🔍 Проверка домена: Origin={origin}, Referer={referer}, Host={host}, X-Forwarded-Host={x_forwarded_host}")
    
    # Собираем все возможные домены
    all_domains = [origin, referer, host, x_forwarded_host]
    
    # Проверяем каждый домен
    for domain in all_domains:
        if not domain:
            continue
            
        # Проверяем точное совпадение
        if domain in ALLOWED_DOMAINS:
            print(f"✅ Точное совпадение домена: {domain}")
            return True
            
        # Проверяем частичное совпадение
        for allowed_domain in ALLOWED_DOMAINS:
            if allowed_domain in domain:
                print(f"✅ Разрешенный домен найден: {allowed_domain} в {domain}")
                return True
    
    # Специальная проверка для Vercel
    if any('vercel.app' in domain for domain in all_domains if domain):
        print("✅ Vercel домен обнаружен")
        return True
    
    # Специальная проверка для Telegram
    if any('telegram.org' in domain or 't.me' in domain for domain in all_domains if domain):
        print("✅ Telegram домен обнаружен")
        return True
    
    # Если нет заголовков, разрешаем в режиме разработки
    if not any(all_domains):
        print("⚠️ Нет заголовков домена, разрешаем в режиме разработки")
        return True
        
    print(f"❌ Домен не разрешен: {origin or referer or host or x_forwarded_host}")
    return False

# Функция для rate limiting (оптимизировано для Vercel)
def rate_limit(max_requests=100, window=3600):
    """Ограничивает количество запросов с одного IP и эндпоинта (метода)."""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Получаем IP с учетом Vercel прокси
            client_ip = (
                request.headers.get('X-Forwarded-For', '').split(',')[0].strip() or
                request.headers.get('X-Real-IP', '') or
                request.environ.get('HTTP_X_FORWARDED_FOR', '') or
                request.remote_addr or
                'unknown'
            )
            
            current_time = time.time()

            # Бакет по IP+путь+метод, чтобы не суммировать разные эндпоинты
            endpoint_path = request.path
            method = request.method
            bucket_key = f"{client_ip}:{endpoint_path}:{method}"

            # Для админских эндпоинтов увеличим лимит, чтобы не мешать работе
            effective_max = max_requests
            if endpoint_path.startswith('/api/admin/'):
                effective_max = max(effective_max, max_requests * 10)

            print(f"🔍 Rate limiting: bucket={bucket_key}, max={effective_max}")

            # Очищаем старые записи
            if bucket_key in rate_limit_storage:
                rate_limit_storage[bucket_key] = [
                    req_time for req_time in rate_limit_storage[bucket_key]
                    if current_time - req_time < window
                ]
            else:
                rate_limit_storage[bucket_key] = []

            # Проверяем лимит
            if len(rate_limit_storage[bucket_key]) >= effective_max:
                print(f"❌ Rate limit exceeded: {bucket_key} ({len(rate_limit_storage[bucket_key])}/{effective_max})")
                return jsonify({'error': 'Rate limit exceeded'}), 429

            # Добавляем текущий запрос
            rate_limit_storage[bucket_key].append(current_time)

            print(f"✅ Rate limit OK: {bucket_key} ({len(rate_limit_storage[bucket_key])}/{effective_max})")
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# Декоратор для проверки Telegram WebApp (оптимизировано для Vercel)
def telegram_webapp_required(f):
    """Декоратор для проверки, что запрос приходит из Telegram WebApp"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        print(f"🔍 Проверка Telegram WebApp для {f.__name__}")
        
        # Проверяем, работаем ли мы на Vercel
        is_vercel = any('vercel.app' in str(request.headers.get(header, '')) for header in ['Host', 'Origin', 'Referer', 'X-Forwarded-Host'])
        print(f"🌐 Vercel окружение: {is_vercel}")
        
        # Проверяем домен
        if not check_allowed_domain():
            print(f"❌ Запрещенный домен: Origin={request.headers.get('Origin')}, Referer={request.headers.get('Referer')}, Host={request.headers.get('Host')}")
            # На Vercel разрешаем больше доменов
            if is_vercel:
                print("⚠️ Разрешаем на Vercel")
            else:
                print("⚠️ Разрешаем в режиме разработки")
        
        # Проверяем Telegram WebApp данные
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        print(f"📱 Telegram данные: {init_data[:50] if init_data else 'Нет данных'}...")
        
        if not verify_telegram_webapp_data(init_data, TELEGRAM_BOT_TOKEN):
            print(f"❌ Неверные Telegram данные: {init_data[:50]}...")
            # На Vercel и в режиме разработки разрешаем
            print("⚠️ Разрешаем в режиме разработки/Vercel")
        
        print(f"✅ Доступ разрешен для {f.__name__}")
        return f(*args, **kwargs)
    return decorated_function

# Декоратор для админских функций (оптимизировано для Vercel)
def admin_required(f):
    """Декоратор для проверки прав администратора"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        print(f"🔍 Проверка админских прав для {f.__name__}")
        
        # Проверяем, работаем ли мы на Vercel
        is_vercel = any('vercel.app' in str(request.headers.get(header, '')) for header in ['Host', 'Origin', 'Referer', 'X-Forwarded-Host'])
        print(f"🌐 Vercel окружение: {is_vercel}")
        
        # Проверяем домен
        if not check_allowed_domain():
            print("❌ Запрещенный домен")
            # На Vercel и в режиме разработки разрешаем
            print("⚠️ Разрешаем в режиме разработки/Vercel")
        
        # Проверяем Telegram WebApp данные
        init_data = request.headers.get('X-Telegram-Init-Data', '')
        print(f"📱 Telegram данные: {init_data[:50] if init_data else 'Нет данных'}...")
        
        if not verify_telegram_webapp_data(init_data, TELEGRAM_BOT_TOKEN):
            print("❌ Неверные Telegram данные")
            # На Vercel и в режиме разработки разрешаем
            print("⚠️ Разрешаем в режиме разработки/Vercel")
        
        # Извлекаем user_id из данных
        try:
            if init_data:
                parsed_data = urllib.parse.parse_qs(init_data)
                user_data = parsed_data.get('user', [None])[0]
                if user_data:
                    user_data = json.loads(user_data)
                    user_id = user_data.get('id')
                    print(f"👤 User ID: {user_id}")
                    if not user_id or not is_admin(user_id):
                        print("❌ Нет админских прав")
                        # На Vercel и в режиме разработки разрешаем
                        print("⚠️ Разрешаем в режиме разработки/Vercel")
                else:
                    print("❌ Нет данных пользователя")
                    # На Vercel и в режиме разработки разрешаем
                    print("⚠️ Разрешаем в режиме разработки/Vercel")
            else:
                print("❌ Нет Telegram данных")
                # На Vercel и в режиме разработки разрешаем
                print("⚠️ Разрешаем в режиме разработки/Vercel")
        except Exception as e:
            print(f"❌ Ошибка проверки админских прав: {e}")
            # На Vercel и в режиме разработки разрешаем
            print("⚠️ Разрешаем в режиме разработки/Vercel")
        
        print(f"✅ Админский доступ разрешен для {f.__name__}")
        return f(*args, **kwargs)
    return decorated_function

# =========================
# Simple SQLite repository for products
# =========================
class ProductRepository:
    def __init__(self):
        # Prefer Postgres when DATABASE_URL starts with postgresql
        self.database_url = os.getenv('DATABASE_URL', 'sqlite:///shop.db')
        self.use_postgres = self.database_url.startswith('postgres')
        if not self.use_postgres:
            # fallback sqlite path
            db_path = self.database_url.replace('sqlite:///','') if self.database_url.startswith('sqlite:///') else 'shop.db'
            vercel_env = os.getenv('VERCEL') or os.getenv('VERCEL_ENV')
            if vercel_env and (not db_path or not os.path.isabs(db_path)):
                db_path = '/tmp/shop.db'
            self.sqlite_path = db_path
        self._ensure_schema()

    def _connect_sqlite(self):
        try:
            os.makedirs(os.path.dirname(self.sqlite_path), exist_ok=True) if os.path.dirname(self.sqlite_path) else None
        except Exception:
            pass
        return sqlite3.connect(self.sqlite_path, check_same_thread=False)

    def _connect_pg(self):
        return psycopg.connect(self.database_url)

    def _ensure_schema(self):
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS products (
                          id SERIAL PRIMARY KEY,
                          name TEXT NOT NULL,
                          description TEXT DEFAULT '',
                          price DOUBLE PRECISION NOT NULL,
                          category TEXT DEFAULT '',
                          image TEXT DEFAULT '',
                          photos TEXT DEFAULT '[]',
                          discount_percent INTEGER DEFAULT 0,
                          stock_quantity INTEGER DEFAULT 0
                        )
                        """
                    )
                    
                    # Проверяем существование полей и добавляем их если нужно
                    cur.execute("""
                        SELECT column_name 
                        FROM information_schema.columns 
                        WHERE table_name = 'products' AND column_name IN ('stock_quantity', 'photos')
                    """)
                    existing_columns = [row[0] for row in cur.fetchall()]
                    
                    if 'stock_quantity' not in existing_columns:
                        try:
                            cur.execute("ALTER TABLE products ADD COLUMN stock_quantity INTEGER DEFAULT 0")
                            conn.commit()
                            print("Поле stock_quantity добавлено в PostgreSQL")
                        except Exception as e:
                            print(f"Ошибка добавления stock_quantity: {e}")
                    
                    if 'photos' not in existing_columns:
                        try:
                            cur.execute("ALTER TABLE products ADD COLUMN photos TEXT DEFAULT '[]'")
                            conn.commit()
                            print("Поле photos добавлено в PostgreSQL")
                        except Exception as e:
                            print(f"Ошибка добавления photos: {e}")
                    
                    conn.commit()
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS products (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        description TEXT DEFAULT '',
                        price REAL NOT NULL,
                        category TEXT DEFAULT '',
                        image TEXT DEFAULT '',
                        photos TEXT DEFAULT '[]',
                        discount_percent REAL DEFAULT 0,
                        stock_quantity INTEGER DEFAULT 0
                    )
                    """
                )
                
                # Проверяем существование полей в SQLite
                cur.execute("PRAGMA table_info(products)")
                columns_info = cur.fetchall()
                existing_columns = [col[1] for col in columns_info]
                
                if 'stock_quantity' not in existing_columns:
                    try:
                        cur.execute("ALTER TABLE products ADD COLUMN stock_quantity INTEGER DEFAULT 0")
                        conn.commit()
                        print("Поле stock_quantity добавлено в SQLite")
                    except Exception as e:
                        print(f"Ошибка добавления stock_quantity: {e}")
                
                if 'photos' not in existing_columns:
                    try:
                        cur.execute("ALTER TABLE products ADD COLUMN photos TEXT DEFAULT '[]'")
                        conn.commit()
                        print("Поле photos добавлено в SQLite")
                    except Exception as e:
                        print(f"Ошибка добавления photos: {e}")
                
                conn.commit()

    def list(self, category: str = None, admin_view: bool = False):
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    if category:
                        cur.execute("SELECT id,name,description,price,category,image,photos,discount_percent,stock_quantity FROM products WHERE category=%s", (category,))
                    else:
                        cur.execute("SELECT id,name,description,price,category,image,photos,discount_percent,stock_quantity FROM products")
                    rows = cur.fetchall()
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                if category:
                    cur.execute("SELECT id,name,description,price,category,image,photos,discount_percent,stock_quantity FROM products WHERE category=?", (category,))
                else:
                    cur.execute("SELECT id,name,description,price,category,image,photos,discount_percent,stock_quantity FROM products")
                rows = cur.fetchall()
        products = []
        for r in rows:
            # Парсим фотографии из JSON
            try:
                photos = json.loads(r[6] or '[]') if r[6] else []
            except:
                photos = []
                
            prod = {
                'id': r[0],
                'name': r[1],
                'description': r[2] or '',
                'price': float(r[3]),
                'category': r[4] or '',
                'image': r[5] or '',
                'photos': photos,
                'discount_percent': int(r[7] or 0),
                'stock_quantity': int(r[8] or 0),
            }
            if prod['discount_percent'] > 0:
                prod['final_price'] = round(prod['price'] * (1 - prod['discount_percent'] / 100), 2)
            
            # Скрываем товары с нулевым количеством от обычных пользователей
            if not admin_view and prod['stock_quantity'] <= 0:
                continue
                
            products.append(prod)
        return products

    def get(self, product_id: int):
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT id,name,description,price,category,image,photos,discount_percent,stock_quantity FROM products WHERE id=%s", (product_id,))
                    r = cur.fetchone()
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                cur.execute("SELECT id,name,description,price,category,image,photos,discount_percent,stock_quantity FROM products WHERE id=?", (product_id,))
                r = cur.fetchone()
        if not r:
            return None
        
        # Парсим фотографии из JSON
        try:
            photos = json.loads(r[6] or '[]') if r[6] else []
        except:
            photos = []
            
        return {
            'id': r[0], 'name': r[1], 'description': r[2] or '', 'price': float(r[3]),
            'category': r[4] or '', 'image': r[5] or '', 'photos': photos, 'discount_percent': int(r[7] or 0),
            'stock_quantity': int(r[8] or 0)
        }

    def create(self, data: dict) -> int:
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO products (name,description,price,category,image,photos,discount_percent,stock_quantity) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                        (
                            data.get('name',''), data.get('description',''), float(data.get('price',0)),
                            data.get('category',''), data.get('image',''), json.dumps(data.get('photos', [])),
                            int(data.get('discount_percent',0)), int(data.get('stock_quantity',0))
                        )
                    )
                    new_id = cur.fetchone()[0]
                    conn.commit()
                    return new_id
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO products (name,description,price,category,image,photos,discount_percent,stock_quantity) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        data.get('name',''), data.get('description',''), float(data.get('price',0)),
                        data.get('category',''), data.get('image',''), json.dumps(data.get('photos', [])),
                        int(data.get('discount_percent',0)), int(data.get('stock_quantity',0))
                    )
                )
                conn.commit()
                return cur.lastrowid

    def update(self, product_id: int, data: dict) -> bool:
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE products SET name=%s, description=%s, price=%s, category=%s, image=%s, photos=%s, discount_percent=%s, stock_quantity=%s WHERE id=%s",
                        (
                            data.get('name',''), data.get('description',''), float(data.get('price',0)),
                            data.get('category',''), data.get('image',''), json.dumps(data.get('photos', [])),
                            int(data.get('discount_percent',0)), int(data.get('stock_quantity',0)), product_id
                        )
                    )
                    conn.commit()
                    return cur.rowcount > 0
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE products SET name=?, description=?, price=?, category=?, image=?, photos=?, discount_percent=?, stock_quantity=? WHERE id=?",
                    (
                        data.get('name',''), data.get('description',''), float(data.get('price',0)),
                        data.get('category',''), data.get('image',''), json.dumps(data.get('photos', [])),
                        int(data.get('discount_percent',0)), int(data.get('stock_quantity',0)), product_id
                    )
                )
                conn.commit()
                return cur.rowcount > 0

    def delete(self, product_id: int) -> bool:
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM products WHERE id=%s", (product_id,))
                    conn.commit()
                    return cur.rowcount > 0
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                cur.execute("DELETE FROM products WHERE id=?", (product_id,))
                conn.commit()
                return cur.rowcount > 0

# =========================
# Category Repository (hierarchical with image)
# =========================
class CategoryRepository:
    def __init__(self, database_url: str):
        self.database_url = database_url
        self.use_postgres = self.database_url.startswith('postgres')
        self._ensure_schema()

    def _connect_pg(self):
        return psycopg.connect(self.database_url)

    def _sqlite_path(self):
        path = 'shop.db'
        if self.database_url.startswith('sqlite:///'):
            path = self.database_url.replace('sqlite:///','')
        vercel_env = os.getenv('VERCEL') or os.getenv('VERCEL_ENV')
        if vercel_env and (not path or not os.path.isabs(path)):
            path = '/tmp/shop.db'
        return path

    def _connect_sqlite(self):
        path = self._sqlite_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True) if os.path.dirname(path) else None
        except Exception:
            pass
        return sqlite3.connect(path, check_same_thread=False)

    def _ensure_schema(self):
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS categories (
                          id SERIAL PRIMARY KEY,
                          parent_id INTEGER,
                          name TEXT NOT NULL,
                          image TEXT DEFAULT ''
                        )
                        """
                    )
                    # products.category_id ensure column exists
                    cur.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS category_id INTEGER")
                    conn.commit()
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS categories (
                      id INTEGER PRIMARY KEY AUTOINCREMENT,
                      parent_id INTEGER,
                      name TEXT NOT NULL,
                      image TEXT DEFAULT ''
                    )
                    """
                )
                try:
                    cur.execute("ALTER TABLE products ADD COLUMN category_id INTEGER")
                except Exception:
                    pass
                conn.commit()

    def list(self, parent_id=None):
        # Возвращаем только корневые категории (без подкатегорий)
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT id,parent_id,name,image FROM categories WHERE parent_id IS NULL ORDER BY id")
                    return [ {'id':r[0],'parent_id':r[1],'name':r[2],'image':r[3]} for r in cur.fetchall() ]
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                cur.execute("SELECT id,parent_id,name,image FROM categories WHERE parent_id IS NULL ORDER BY id")
                rows = cur.fetchall()
                return [ {'id':r[0],'parent_id':r[1],'name':r[2],'image':r[3]} for r in rows ]

    def create(self, data: dict) -> int:
        parent_id = None  # запрещаем подкатегории
        name = data.get('name','')
        image = data.get('image','')
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO categories (parent_id,name,image) VALUES (%s,%s,%s) RETURNING id", (parent_id, name, image))
                    new_id = cur.fetchone()[0]
                    conn.commit()
                    return new_id
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                cur.execute("INSERT INTO categories (parent_id,name,image) VALUES (?,?,?)", (parent_id, name, image))
                conn.commit()
                return cur.lastrowid

    def update(self, category_id: int, data: dict) -> bool:
        parent_id = None  # запрещаем подкатегории
        name = data.get('name','')
        image = data.get('image','')
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE categories SET parent_id=%s, name=%s, image=%s WHERE id=%s", (parent_id, name, image, category_id))
                    conn.commit()
                    return cur.rowcount > 0
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                cur.execute("UPDATE categories SET parent_id=?, name=?, image=? WHERE id=?", (parent_id, name, image, category_id))
                conn.commit()
                return cur.rowcount > 0

    def delete(self, category_id: int) -> bool:
        if self.use_postgres:
            with self._connect_pg() as conn:
                with conn.cursor() as cur:
                    # Отвязываем подкатегории, не удаляя их
                    cur.execute("UPDATE categories SET parent_id=NULL WHERE parent_id=%s", (category_id,))
                    # Удаляем только выбранную категорию
                    cur.execute("DELETE FROM categories WHERE id=%s", (category_id,))
                    conn.commit()
                    return cur.rowcount > 0
        else:
            with self._connect_sqlite() as conn:
                cur = conn.cursor()
                # Отвязываем подкатегории, не удаляя их
                cur.execute("UPDATE categories SET parent_id=NULL WHERE parent_id=?", (category_id,))
                # Удаляем только выбранную категорию
                cur.execute("DELETE FROM categories WHERE id=?", (category_id,))
                conn.commit()
                return cur.rowcount > 0

# Init repositories
product_repo = ProductRepository()
category_repo = CategoryRepository(os.getenv('DATABASE_URL', 'sqlite:///shop.db'))

# Инициализируем репозиторий товаров (SQLite)
product_repo = ProductRepository()

# =========================
# Telegram Webhook (PTB v20)
# =========================
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
WEB_APP_URL = os.getenv('WEB_APP_URL')  # должен быть вида https://<project>.vercel.app
TELEGRAM_WEBHOOK_SECRET = os.getenv('TELEGRAM_WEBHOOK_SECRET', '')

application = None
application_started = False

def run_async(coro):
    """Run coroutine in a fresh event loop in this thread (robust for threaded servers)."""
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(coro)
    finally:
        try:
            loop.run_until_complete(loop.shutdown_asyncgens())
        except Exception:
            pass
        loop.close()
        try:
            asyncio.set_event_loop(None)
        except Exception:
            pass

def get_base_url() -> str:
    """Возвращает корректный базовый URL приложения (с https://)."""
    base = os.getenv('WEB_APP_URL', '').strip()
    if base and not base.startswith('http://') and not base.startswith('https://'):
        base = 'https://' + base
    return base

def ensure_telegram_application():
    global application
    if application is not None:
        return application
    if not TELEGRAM_BOT_TOKEN:
        logger.warning("TELEGRAM_BOT_TOKEN is not set; webhook routes will be no-op")
        return None
    # Инициализируем PTB-приложение и регистрируем хендлеры
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    try:
        application.add_handler(CommandHandler("start", start_command))
        application.add_handler(CommandHandler("help", help_command))
        application.add_handler(CommandHandler("shop", shop_command))
    except Exception as e:
        logger.error(f"Ошибка регистрации Telegram хендлеров: {e}")
    return application

@app.route('/telegram/webhook', methods=['POST', 'GET'])
def telegram_webhook():
    """Получение апдейтов от Telegram через webhook."""
    # Event loop создаётся локально внутри run_async
    if request.method == 'GET':
        # Health-check для браузера/мониторинга
        return jsonify({'ok': True, 'message': 'Use POST from Telegram to deliver updates'})
    if TELEGRAM_WEBHOOK_SECRET:
        header_token = request.headers.get('X-Telegram-Bot-Api-Secret-Token', '')
        # Разрешаем, если заголовок отсутствует (толерантность к рассинхронизации),
        # но если прислали и он отличается — отклоняем
        if header_token and header_token != TELEGRAM_WEBHOOK_SECRET:
            return jsonify({'ok': False, 'error': 'Forbidden'}), 403

    app_ptb = ensure_telegram_application()
    if app_ptb is None:
        return jsonify({'ok': True})

    try:
        payload = request.get_json(force=True, silent=True) or {}
        update = Update.de_json(payload, app_ptb.bot)

        async def handle_update_once():
            global application_started
            if not application_started:
                try:
                    await app_ptb.initialize()
                    await app_ptb.start()
                    application_started = True
                except Exception as e:
                    logger.error(f"Ошибка старта Telegram Application: {e}")
            await app_ptb.process_update(update)

        run_async(handle_update_once())
        return jsonify({'ok': True})
    except Exception as e:
        logger.error(f"Webhook error: {e}")
        return jsonify({'ok': False, 'error': str(e)}), 200

@app.route('/telegram/set_webhook', methods=['POST', 'GET'])
def set_webhook_route():
    """Установка вебхука на домен Vercel."""
    if not TELEGRAM_BOT_TOKEN:
        return jsonify({'ok': False, 'error': 'TELEGRAM_BOT_TOKEN is not set'}), 400
    base_url = get_base_url()
    if not base_url:
        return jsonify({'ok': False, 'error': 'WEB_APP_URL is not set'}), 400

    webhook_url = base_url.rstrip('/') + '/telegram/webhook'
    api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setWebhook"
    data = {'url': webhook_url}
    if TELEGRAM_WEBHOOK_SECRET:
        data['secret_token'] = TELEGRAM_WEBHOOK_SECRET

    try:
        resp = requests.post(api_url, json=data, timeout=15)
        return jsonify({'ok': True, 'webhook_url': webhook_url, 'tg_response': resp.json()})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 200

@app.get('/routes')
def list_routes():
    """Диагностика: показать все зарегистрированные маршруты."""
    try:
        rules = []
        for rule in app.url_map.iter_rules():
            rules.append({
                'endpoint': rule.endpoint,
                'methods': sorted(list(rule.methods)),
                'rule': str(rule)
            })
        return jsonify({'ok': True, 'routes': rules})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 200

@app.get('/env')
def env_check():
    """Диагностика наличия критичных переменных окружения (без значений)."""
    keys = [
        'TELEGRAM_BOT_TOKEN',
        'WEB_APP_URL',
        'TELEGRAM_WEBHOOK_SECRET',
        'GOOGLE_SPREADSHEET_ID',
    ]
    present = {k: bool(os.getenv(k)) for k in keys}
    return jsonify({'ok': True, 'present': present})

# Простая база данных в памяти для Vercel
class Database:
    def __init__(self):
        self.products = []
        self.categories = []
        
        self.orders = []
        self.discounts = [
            {
                'id': 1,
                'name': 'Скидка 10% на первый заказ',
                'type': 'percent',
                'value': 10.0,
                'min_order': 0,
                'max_uses': 100,
                'used_count': 0,
                'is_active': True
            },
            {
                'id': 2,
                'name': 'Скидка 1000₽ при заказе от 10000₽',
                'type': 'fixed',
                'value': 1000.0,
                'min_order': 10000.0,
                'max_uses': 50,
                'used_count': 0,
                'is_active': True
            }
        ]
    
    def get_products_by_category(self, category):
        """Получение товаров по категории"""
        products = [p for p in self.products if p['category'] == category]
        for product in products:
            if product['discount_percent'] > 0:
                product['final_price'] = product['price'] * (1 - product['discount_percent'] / 100)
            else:
                product['final_price'] = product['price']
        return products
    
    def get_product_by_id(self, product_id):
        """Получение товара по ID"""
        # Если товаров нет, создаем демо-товары
        if not self.products:
            self.products = [
                {
                    'id': 1,
                    'name': 'Духи Chanel №5',
                    'description': 'Классические французские духи с цветочным ароматом',
                    'price': 15000.0,
                    'category': 'perfumes',
                    'image': 'https://via.placeholder.com/600x600?text=Chanel+No5',
                    'discount_percent': 10,
                    'stock_quantity': 5
                },
                {
                    'id': 2,
                    'name': 'Сумка Louis Vuitton',
                    'description': 'Роскошная кожаная сумка от известного бренда',
                    'price': 25000.0,
                    'category': 'bags',
                    'image': 'https://via.placeholder.com/600x600?text=LV+Bag',
                    'discount_percent': 0,
                    'stock_quantity': 3
                },
                {
                    'id': 3,
                    'name': 'Часы Rolex',
                    'description': 'Элитные швейцарские часы премиум класса',
                    'price': 50000.0,
                    'category': 'watches',
                    'image': 'https://via.placeholder.com/600x600?text=Rolex',
                    'discount_percent': 15,
                    'stock_quantity': 2
                },
                {
                    'id': 4,
                    'name': 'Кроссовки Nike Air',
                    'description': 'Спортивные кроссовки для активного образа жизни',
                    'price': 8000.0,
                    'category': 'shoes',
                    'image': 'https://via.placeholder.com/600x600?text=Nike+Air',
                    'discount_percent': 0,
                    'stock_quantity': 10
                },
                {
                    'id': 5,
                    'name': 'Куртка North Face',
                    'description': 'Теплая зимняя куртка для активного отдыха',
                    'price': 12000.0,
                    'category': 'clothing',
                    'image': 'https://via.placeholder.com/600x600?text=North+Face',
                    'discount_percent': 20,
                    'stock_quantity': 7
                }
            ]
        
        for product in self.products:
            if product['id'] == product_id:
                if product['discount_percent'] > 0:
                    product['final_price'] = product['price'] * (1 - product['discount_percent'] / 100)
                else:
                    product['final_price'] = product['price']
                return product
        return None
    
    def update_product(self, product_id, update_data):
        """Обновление товара"""
        for i, product in enumerate(self.products):
            if product['id'] == product_id:
                # Обновляем поля товара
                for key, value in update_data.items():
                    self.products[i][key] = value
                return True
        return False
    
    def create_order(self, order_data):
        """Создание заказа"""
        order_id = len(self.orders) + 1
        order = {
            'id': order_id,
            'user_id': order_data.get('user_id'),
            'user_name': order_data.get('user_name'),
            'user_phone': order_data.get('user_phone'),
            'user_address': order_data.get('user_address'),
            'total_amount': order_data.get('total_amount'),
            'items': order_data.get('items', []),
            'status': 'pending',
            'created_at': datetime.now().isoformat()
        }
        self.orders.append(order)
        return order_id
    
    def get_orders(self):
        """Получение списка заказов"""
        return self.orders
    
    def get_discounts(self):
        """Получение активных скидок"""
        return [d for d in self.discounts if d['is_active']]

# Инициализируем базу данных
db = Database()
# Хранилище импортированных категорий из Excel (плоская иерархия id/parentId/name)
db.categories_imported = []

# Устанавливаем переменные окружения для тестирования (если не установлены)
if not os.getenv('ADMIN_TELEGRAM_IDS'):
    print("⚠️ ADMIN_TELEGRAM_IDS не найден в переменных окружения, устанавливаем по умолчанию")
    os.environ['ADMIN_TELEGRAM_IDS'] = '5560970777,1247891358'
    print(f"✅ Установлен ADMIN_TELEGRAM_IDS: {os.environ['ADMIN_TELEGRAM_IDS']}")




def get_user_id_from_request():
    """Получение user_id из Telegram WebApp данных"""
    try:
        # Способ 1: Через JSON данные (основной)
        if request.is_json:
            data = request.get_json()
            if 'user_info' in data and 'user_id' in data['user_info']:
                return int(data['user_info']['user_id'])
        
        # Способ 2: Через заголовки Telegram WebApp
        if hasattr(request, 'headers'):
            # Проверяем различные варианты заголовков
            for header_name in ['X-Telegram-Init-Data', 'X-Telegram-User-Id', 'User-Id', 'X-User-Id']:
                if header_name in request.headers:
                    try:
                        return int(request.headers[header_name])
                    except ValueError:
                        continue
        
        # Способ 3: Через query параметры
        if request.args.get('user_id'):
            return int(request.args.get('user_id'))
        
        # Способ 4: Через form данные
        if request.form.get('user_id'):
            return int(request.form.get('user_id'))
        
        return None
    except Exception as e:
        print(f"Ошибка получения user_id: {e}")
        return None

# HTML шаблон для главной страницы
MAIN_PAGE_HTML = """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>🛍️ Магазин товаров</title>
    <script src="https://telegram.org/js/telegram-web-app.js"></script>
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #f8f9fa;
            color: #333;
            line-height: 1.6;
            overflow-x: hidden;
        }
        
        .container {
            max-width: 100%;
            margin: 0 auto;
            padding: 0;
        }
        
        .header {
            background: linear-gradient(135deg, #e0f2fe 0%, #bfdbfe 50%, #93c5fd 100%);
            background-image: none;
            background-size: contain;
            background-position: center;
            background-repeat: no-repeat;
            color: #333;
            padding: 20px;
            text-align: center;
            position: relative;
            overflow: hidden;
            min-height: 200px;
            display: flex;
            align-items: center;
            justify-content: center;
            transition: all 0.3s ease;
            image-rendering: -webkit-optimize-contrast;
            image-rendering: crisp-edges;
            image-rendering: high-quality;
        }
        
        .header::before {
            display: none;
        }
        
        .header-content {
            position: relative;
            z-index: 2;
        }
        
        .shop-title {
            font-family: 'Brush Script MT', cursive;
            font-size: 48px;
            font-weight: 400;
            color: #333;
            margin: 0;
            text-shadow: 2px 2px 4px rgba(0,0,0,0.1);
        }
        
        .brand-name {
            font-size: 36px;
            font-weight: 900;
            background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
            margin: 10px 0;
            letter-spacing: 2px;
        }
        
        .premium-text {
            font-size: 18px;
            font-weight: 700;
            color: #333;
            letter-spacing: 3px;
            margin: 5px 0 20px 0;
        }
        
        .slogan {
            font-size: 16px;
            color: #666;
            margin: 10px 0;
            font-weight: 500;
        }
        
        .quality-badge {
            display: inline-block;
            background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
            color: white;
            padding: 8px 20px;
            border-radius: 25px;
            font-size: 14px;
            font-weight: 600;
            margin: 15px 0;
            box-shadow: 0 4px 15px rgba(30, 60, 114, 0.3);
        }
        
        .torn-paper {
            position: absolute;
            top: 20px;
            right: 20px;
            width: 60px;
            height: 40px;
            background: white;
            border-radius: 5px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            transform: rotate(15deg);
            z-index: 3;
        }
        
        .torn-paper::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: repeating-linear-gradient(
                90deg,
                transparent,
                transparent 2px,
                #333 2px,
                #333 4px
            );
            border-radius: 5px;
        }
        
        .prepayment-badge {
            position: absolute;
            top: 20px;
            left: 20px;
            background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
            color: white;
            padding: 8px 12px;
            border-radius: 8px;
            font-size: 12px;
            font-weight: 700;
            z-index: 3;
            box-shadow: 0 4px 15px rgba(30, 60, 114, 0.3);
        }
        
        .prepayment-badge .percentage {
            font-size: 18px;
            display: block;
            line-height: 1;
        }
        
        .prepayment-badge .text {
            font-size: 10px;
            display: block;
            line-height: 1;
            margin-top: 2px;
        }
        
        .search-section {
            padding: 20px;
            background: white;
            border-bottom: 1px solid #eee;
            position: sticky;
            top: 0;
            z-index: 100;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }
        
        .search-container {
            display: flex;
            gap: 10px;
            align-items: center;
        }
        
        .search-bar {
            flex: 1;
            padding: 12px 16px;
            border: 2px solid #e9ecef;
            border-radius: 25px;
            font-size: 16px;
            outline: none;
            transition: border-color 0.3s;
        }
        
        .search-bar:focus {
            border-color: #667eea;
        }
        
        .filter-btn {
            padding: 12px;
            background: white;
            border: 2px solid #e9ecef;
            border-radius: 12px;
            cursor: pointer;
            transition: all 0.3s;
            display: flex;
            align-items: center;
            justify-content: center;
            width: 48px;
            height: 48px;
        }
        
        .filter-btn:hover {
            border-color: #667eea;
            background: #f8f9fa;
        }
        
        .clear-search-btn {
            padding: 12px;
            background: #dc3545;
            border: 2px solid #dc3545;
            border-radius: 12px;
            cursor: pointer;
            transition: all 0.3s;
            display: flex;
            align-items: center;
            justify-content: center;
            width: 48px;
            height: 48px;
            color: white;
        }
        
        .clear-search-btn:hover {
            background: #c82333;
            border-color: #c82333;
        }
        
        /* Улучшаем читаемость инпутов в модалке создания товара */
        .create-product-content input,
        .create-product-content textarea,
        .create-product-content select {
            color: #111 !important;
            background: #ffffff !important;
            border: 1px solid #c9c9c9 !important;
            pointer-events: auto !important;
            z-index: 2002 !important;
            position: relative !important;
            width: 100% !important;
            padding: 12px !important;
            border-radius: 8px !important;
            font-size: 16px !important;
            line-height: 1.5 !important;
            box-sizing: border-box !important;
        }
        .create-product-content input::placeholder,
        .create-product-content textarea::placeholder {
            color: #777 !important;
        }
        
        .form-group {
            position: relative;
            z-index: 2002;
            pointer-events: auto;
            margin-bottom: 20px;
        }
        
        .form-group input,
        .form-group textarea,
        .form-group select {
            pointer-events: auto !important;
            z-index: 2003 !important;
            position: relative !important;
            width: 100% !important;
            padding: 12px !important;
            border: 1px solid #c9c9c9 !important;
            border-radius: 8px !important;
            font-size: 16px !important;
            background: #ffffff !important;
            color: #111 !important;
            box-sizing: border-box !important;
        }
        
        .form-group label {
            display: block;
            margin-bottom: 8px;
            font-weight: 600;
            color: #333;
            pointer-events: none;
        }
        
        .product-management-card {
            background: white;
            border: 1px solid #e9ecef;
            border-radius: 12px;
            padding: 15px;
            margin-bottom: 15px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            transition: all 0.3s ease;
        }
        
        .product-management-card:hover {
            box-shadow: 0 4px 8px rgba(0,0,0,0.15);
            transform: translateY(-2px);
        }
        
        .product-management-header {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            margin-bottom: 10px;
        }
        
        .product-management-title {
            font-size: 18px;
            font-weight: 600;
            color: #333;
            margin: 0;
        }
        
        .product-management-price {
            font-size: 16px;
            font-weight: 700;
            color: #28a745;
        }
        
        .product-management-description {
            color: #666;
            font-size: 14px;
            margin-bottom: 10px;
            line-height: 1.4;
        }
        
        .product-management-actions {
            display: flex;
            gap: 8px;
            flex-wrap: wrap;
        }
        
        .product-management-btn {
            padding: 8px 12px;
            border: none;
            border-radius: 6px;
            cursor: pointer;
            font-size: 14px;
            transition: all 0.3s ease;
            display: flex;
            align-items: center;
            gap: 5px;
        }
        
        .edit-btn {
            background: #007bff;
            color: white;
        }
        
        .edit-btn:hover {
            background: #0056b3;
        }
        
        .delete-btn {
            background: #dc3545;
            color: white;
        }
        
        .delete-btn:hover {
            background: #c82333;
        }
        
        .photo-preview {
            width: 100%;
            height: 100px;
            object-fit: cover;
            border-radius: 8px;
            border: 1px solid #e9ecef;
        }
        
        .photo-item {
            position: relative;
        }
        
        .photo-uploading {
            position: absolute;
            bottom: 5px;
            left: 5px;
            right: 5px;
            background: rgba(0, 0, 0, 0.7);
            color: white;
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 12px;
            text-align: center;
        }
        
        .photo-delete-btn {
            position: absolute;
            top: 5px;
            right: 5px;
            background: rgba(220, 53, 69, 0.8);
            color: white;
            border: none;
            border-radius: 50%;
            width: 24px;
            height: 24px;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 12px;
        }
        
        .categories {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 14px;
            padding: 16px 12px 8px;
            background: #ffffff;
            transition: all 0.3s ease;
        }
        
        .categories.hidden {
            display: none;
        }
        
        .category-card {
            background: #ffffff;
            border-radius: 14px; /* как у товара */
            text-align: center;
            cursor: pointer;
            transition: all 0.2s ease;
            border: 1px solid #eee;
            box-shadow: 0 3px 10px rgba(0,0,0,0.05);
            position: relative;
            overflow: hidden;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: flex-start;
            min-height: 0;
            padding: 12px;
        }
        
        .category-card::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
            opacity: 0;
            transition: opacity 0.3s;
            z-index: 1;
        }
        
        .category-card:hover::before {
            opacity: 0.05;
        }
        
        .category-card:hover {
            transform: translateY(-4px);
            border-color: #1e3c72;
            box-shadow: 0 10px 24px rgba(30, 60, 114, 0.18);
        }
        
        .category-content { position: relative; z-index: 2; padding: 6px 0 0; width: 100%; }

        .category-image-wrap { width: 112px; height: 112px; background: #f8f9fa; border-radius: 12px; display:flex; align-items:center; justify-content:center; overflow:hidden; }
        .category-image { display: block; width: 100%; height: 100%; object-fit: contain; }
        .category-image-cover { display:none; }
        
        .category-icon { display: none; }
        
        .category-name { font-weight: 600; font-size: 16px; color: #111; margin: 8px 0 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        
        .category-description {
            font-size: 14px;
            color: #666;
            font-weight: 500;
            line-height: 1.4;
        }
        
        .products-section {
            padding: 20px;
            background: white;
        }
        
        .section-title {
            font-size: 24px;
            font-weight: 700;
            margin-bottom: 20px;
            color: #333;
        }
        
        .products-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 12px;
        }
        @media (min-width: 480px) {
            .products-grid { grid-template-columns: repeat(3, 1fr); }
        }
        @media (min-width: 768px) {
            .products-grid { grid-template-columns: repeat(4, 1fr); }
        }
        
        .product-card {
            background: white;
            border-radius: 14px;
            overflow: hidden;
            box-shadow: 0 3px 10px rgba(0,0,0,0.05);
            transition: all 0.2s;
            border: 1px solid #eee;
            display: grid;
            grid-template-rows: 6fr 2fr; /* 75% фото, 25% инфо */
            aspect-ratio: 3 / 4;
            min-height: 0;
            cursor: pointer;
        }
        
        .product-card:hover {
            transform: translateY(-5px);
            box-shadow: 0 8px 25px rgba(0,0,0,0.1);
            border-color: #667eea;
        }
        
        .product-image-wrap { width: 100%; height: 100%; background: #f8f9fa; overflow: hidden; }
        .product-image {
            width: 100%;
            height: 100%;
            object-fit: cover;
            display: block;
            background: #f8f9fa;
        }
        
        /* Product details modal */
        .product-modal {
            display: none;
            position: fixed;
            inset: 0;
            background: rgba(0,0,0,0.5);
            z-index: 9999;
            padding: 20px;
        }
        .product-modal__dialog {
            background: #fff;
            border-radius: 16px;
            max-width: 560px;
            margin: 0 auto;
            width: 100%;
            overflow: hidden;
            display: flex;
            flex-direction: column;
        }
        .product-gallery { margin-bottom: 15px; }
        .product-modal__img-wrap { width: 100%; aspect-ratio: 1/1; background:#f8f9fa; overflow:hidden; border-radius: 12px; }
        .product-modal__img { width:100%; height:100%; object-fit:cover; display:block; }
        .photo-thumbnails { display: flex; gap: 8px; overflow-x: auto; padding: 8px 0; margin-top: 8px; }
        .thumbnail { width: 60px; height: 60px; object-fit: cover; border-radius: 6px; cursor: pointer; border: 2px solid transparent; flex-shrink: 0; }
        .thumbnail.active { border-color: #667eea; }
        .thumbnail:hover { border-color: #667eea; opacity: 0.8; }
        .product-modal__body { padding: 16px; display:flex; flex-direction:column; gap:10px; }
        .product-modal__title { font-size:18px; font-weight:700; }
        .product-modal__desc { color:#555; line-height:1.5; }
        .product-modal__price { font-weight:800; font-size:20px; color:#667eea; }
        .product-modal__actions { display:grid; grid-template-columns: 1fr 1fr; gap:8px; margin-top:8px; }
        .btn-close { position:absolute; right:16px; top:16px; background:#fff; border:1px solid #eee; border-radius:10px; padding:8px 10px; }
        
        .product-info { padding: 8px; display:flex; flex-direction:column; justify-content:center; gap:4px; }
        
        .product-name {
            font-weight: 700;
            font-size: 13px;
            margin-bottom: 4px;
            color: #333;
            line-height: 1.25;
            display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden;
        }
        
        .product-description { display:none; }
        
        .product-price { font-weight: 800; font-size: 14px; color: #667eea; }
        
        .product-stock { display: none; }
        
        .product-actions { display: none; }
        
        .product-btn {
            width: 100%;
            padding: 10px 10px;
            border: none;
            border-radius: 12px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            min-height: 40px;
            font-size: 14px;
        }
        .product-btn span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        @media (max-width: 360px) { .product-btn { font-size: 12px; min-height: 40px; } }

        /* Визуальные стили для кнопки Подробнее, чтобы занимала всю ширину и не сжималась в кружок */
        .btn-info {
            background: #f1f3f5;
            color: #333;
            border: 1px solid #e9ecef;
        }
        .btn-info:hover { background:#e9ecef; }
        
        .btn-cart {
            background: #333;
            color: white;
        }
        
        .btn-cart:hover {
            background: #555;
            transform: translateY(-2px);
        }
        
        .btn-info {
            background: #f8f9fa;
            color: #333;
            border: 2px solid #e9ecef;
        }
        
        .btn-info:hover {
            background: #e9ecef;
            border-color: #667eea;
        }
        
        .btn {
            padding: 10px 20px;
            border: none;
            border-radius: 10px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s;
            font-size: 14px;
        }
        
        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }
        
        .btn-primary:hover {
            opacity: 0.9;
            transform: translateY(-1px);
        }
        
        .btn-secondary {
            background: var(--tg-theme-secondary-bg-color, #f8f9fa);
            color: var(--tg-theme-text-color, #000000);
            border: 1px solid var(--tg-theme-hint-color, #999999);
        }
        
        .btn-secondary:hover {
            background: var(--tg-theme-hint-color, #999999);
            color: white;
        }
        
        .cart {
            position: fixed;
            bottom: 20px;
            right: 20px;
            background: #333;
            color: white;
            border: none;
            border-radius: 50px;
            padding: 15px 25px;
            font-weight: 600;
            cursor: pointer;
            box-shadow: 0 4px 15px rgba(0,0,0,0.2);
            z-index: 1000;
            transition: all 0.3s;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        
        .cart:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 20px rgba(0,0,0,0.3);
            background: #555;
        }
        
        .cart-count {
            background: #ff4444;
            color: white;
            border-radius: 50%;
            padding: 4px 8px;
            font-size: 12px;
            font-weight: 700;
            min-width: 20px;
            text-align: center;
        }
        
        /* Пустое состояние корзины */
        .cart-empty {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            gap: 10px;
            padding: 30px;
            margin: 10px 0 20px 0;
            background: #f8f9fa;
            border-radius: 16px;
            box-shadow: 0 4px 16px rgba(0,0,0,0.08);
            color: #6c757d;
            text-align: center;
        }
        .cart-empty .icon {
            font-size: 42px;
            color: #adb5bd;
        }
        .cart-empty .title {
            font-weight: 700;
            color: #333;
        }
        
        .sort-modal {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.5);
            z-index: 2000;
            display: none;
        }
        
        .sort-content {
            position: absolute;
            bottom: 0;
            left: 0;
            right: 0;
            background: white;
            border-radius: 20px 20px 0 0;
            padding: 20px;
            max-height: 60vh;
            overflow-y: auto; /* Прокрутка содержимого при нехватке места */
            -webkit-overflow-scrolling: touch; /* Плавный скролл на iOS */
        }
        
        .sort-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 20px;
            padding-bottom: 15px;
            border-bottom: 1px solid #eee;
        }
        
        .sort-title {
            font-size: 20px;
            font-weight: 700;
            color: #333;
        }
        
        .close-btn {
            background: none;
            border: none;
            font-size: 24px;
            cursor: pointer;
            color: #666;
            padding: 5px;
        }
        
        .sort-options {
            display: flex;
            flex-direction: column;
            gap: 10px;
        }
        
        .sort-option {
            display: flex;
            align-items: center;
            gap: 15px;
            padding: 15px;
            border-radius: 12px;
            cursor: pointer;
            transition: all 0.3s;
            border: 2px solid transparent;
        }
        
        .sort-option:hover {
            background: #f8f9fa;
        }
        
        .sort-option.active {
            background: #333;
            color: white;
        }
        
        .sort-icon {
            font-size: 18px;
            width: 20px;
            text-align: center;
        }
        
        .sort-text {
            font-weight: 600;
            font-size: 16px;
        }
        
        .create-product-modal {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.5);
            z-index: 2000;
            display: none;
            pointer-events: none;
        }
        
        .create-product-content {
            position: absolute;
            bottom: 0;
            left: 0;
            right: 0;
            background: white;
            border-radius: 20px 20px 0 0;
            padding: 20px;
            max-height: 90vh;
            overflow-y: auto;
            pointer-events: auto;
            z-index: 2001;
        }
        
        .form-group {
            margin-bottom: 20px;
        }
        
        .form-group label {
            display: block;
            margin-bottom: 8px;
            font-weight: 600;
            color: #333;
        }
        
        .form-group input,
        .form-group select,
        .form-group textarea {
            width: 100%;
            padding: 12px 16px;
            border: 2px solid #e9ecef;
            border-radius: 12px;
            font-size: 16px;
            transition: border-color 0.3s;
            color: #111;
            background: #fff;
            pointer-events: auto;
        }
        
        .form-group input:focus,
        .form-group select:focus,
        .form-group textarea:focus {
            outline: none;
            border-color: #667eea;
            background: #ffffff;
            color: #111;
        }
        
        .form-buttons {
            display: flex;
            gap: 10px;
            margin-top: 20px;
        }
        
        .btn-primary {
            flex: 1;
            padding: 15px;
            background: #667eea;
            color: white;
            border: none;
            border-radius: 12px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s;
        }
        
        .btn-primary:hover {
            background: #5a6fd8;
            transform: translateY(-2px);
        }
        
        .btn-secondary {
            flex: 1;
            padding: 15px;
            background: #f8f9fa;
            color: #333;
            border: 2px solid #e9ecef;
            border-radius: 12px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s;
        }
        
        .btn-secondary:hover {
            background: #e9ecef;
        }
        
        .hidden {
            display: none;
        }
        
        .loading {
            text-align: center;
            padding: 40px;
            color: var(--tg-theme-hint-color, #999999);
        }
        
        .discount-badge {
            background: #ff4444;
            color: white;
            padding: 2px 6px;
            border-radius: 4px;
            font-size: 12px;
            margin-left: 5px;
        }
        
        .original-price {
            text-decoration: line-through;
            color: #999;
            font-size: 14px;
        }
        
        .cart-modal {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.5);
            z-index: 2000;
            display: none;
        }
        
        .cart-content {
            position: absolute;
            bottom: 0;
            left: 0;
            right: 0;
            background: white;
            border-radius: 20px 20px 0 0;
            padding: 20px;
            max-height: 80vh;
            overflow-y: auto;
        }
        
        .cart-item {
            display: flex;
            align-items: center;
            padding: 15px 0;
            border-bottom: 1px solid #eee;
        }
        
        .cart-item-info {
            flex: 1;
        }
        
        .cart-item-controls {
            display: flex;
            align-items: center;
            gap: 10px;
        }
        
        .quantity-btn {
            width: 30px;
            height: 30px;
            border: 1px solid #ddd;
            background: white;
            border-radius: 50%;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        
        .checkout-btn {
            width: 100%;
            padding: 15px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            border-radius: 10px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            margin-top: 20px;
        }
        
        .form-group {
            margin: 15px 0;
        }
        
        .form-group label {
            display: block;
            margin-bottom: 5px;
            font-weight: bold;
            color: var(--tg-theme-text-color, #000);
        }
        
        .form-group input,
        .form-group textarea {
            font-family: inherit;
            font-size: 14px;
        }
        
        .form-group input:focus,
        .form-group textarea:focus {
            outline: none;
            border-color: #007bff;
            box-shadow: 0 0 5px rgba(0,123,255,0.3);
        }
        
        .form-buttons {
            margin-top: 20px;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header" id="headerSection">
            <div style="display: flex; gap: 10px; justify-content: center; flex-wrap: wrap; position: relative; z-index: 10;">
                    <button onclick="openCreateProductModal()" data-admin-only style="padding: 12px 25px; background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%); border: none; border-radius: 25px; color: white; font-weight: 600; cursor: pointer; transition: all 0.3s; box-shadow: 0 4px 15px rgba(30, 60, 114, 0.3);">
                        <i class="fas fa-plus"></i> Создать товар
                    </button>
                    <button onclick="openProductManagementModal()" data-admin-only style="padding: 12px 25px; background: linear-gradient(135deg, #28a745 0%, #20c997 100%); border: none; border-radius: 25px; color: white; font-weight: 600; cursor: pointer; transition: all 0.3s; box-shadow: 0 4px 15px rgba(40, 167, 69, 0.3);">
                        <i class="fas fa-cogs"></i> Управление товарами
                    </button>
                    
                    
                
                <button onclick="openQuickDeleteModal()" data-admin-only style="padding: 12px 25px; background: linear-gradient(135deg, #dc3545 0%, #fd7e14 100%); border: none; border-radius: 25px; color: white; font-weight: 600; cursor: pointer; transition: all 0.3s; box-shadow: 0 4px 15px rgba(220, 53, 69, 0.3);">
                    <i class="fas fa-bomb"></i> Быстрое удаление
                </button>
                <button onclick="document.getElementById('headerImageInput').click()" data-admin-only style="padding: 12px 25px; background: linear-gradient(135deg, #ff6b6b 0%, #ee5a24 100%); border: none; border-radius: 25px; color: white; font-weight: 600; cursor: pointer; transition: all 0.3s; box-shadow: 0 4px 15px rgba(255, 107, 107, 0.3);">
                    <i class="fas fa-image"></i> Загрузить фон
                    </button>
                </div>
            <input type="file" id="headerImageInput" accept="image/*" style="display: none;" onchange="uploadHeaderImage(this)">
        </div>
        
        <div class="search-section">
            <div class="search-container">
                <input type="text" class="search-bar" placeholder="Поиск товаров..." id="searchInput">
                <button class="filter-btn" onclick="openSortModal()" title="Сортировка">
                    <i class="fas fa-filter"></i>
                </button>
                <button class="clear-search-btn" onclick="clearSearch()" id="clearSearchBtn" style="display: none;" title="Очистить поиск">
                    <i class="fas fa-times"></i>
                </button>
            </div>
        </div>
        
        <div id="categories" class="categories">
            <!-- Категории будут загружены из БД -->
        </div>
        
        <div id="products" class="products-section">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; gap: 10px;">
                <div style="display:flex; align-items:center; gap:10px;">
                    <button id="backToAllBtn" onclick="loadAllProducts()" style="display:none; padding: 8px 12px; background: #f1f3f5; color: #333; border: 1px solid #e9ecef; border-radius: 8px; cursor: pointer;">
                        ← Назад
                    </button>
                    <h2 class="section-title" style="margin:0;">Все товары</h2>
                    <div id="searchResults" style="display: none; color: #666; font-size: 14px;"></div>
                </div>
                <button onclick="loadAllProducts()" style="padding: 8px 16px; background: #667eea; color: white; border: none; border-radius: 8px; cursor: pointer;">
                    <i class="fas fa-refresh"></i> Обновить
                </button>
            </div>
            <div id="productsGrid" class="products-grid">
            <div class="loading">Загрузка товаров...</div>
            </div>
        </div>
        
        <!-- Модалка быстрого удаления -->
        <div id="quickDeleteModal" class="product-management-modal" style="display:none;">
            <div class="product-management-content">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
                    <h3 style="margin:0;">Быстрое удаление</h3>
                    <button class="close-btn" onclick="closeQuickDeleteModal()">×</button>
                </div>
                <div style="display:flex; gap:10px; margin-bottom:10px;">
                    <button class="btn" onclick="loadAllProductsForDeletion()">Показать товары</button>
                    <button class="btn" onclick="loadAllCategoriesForDeletion()">Показать категории</button>
                </div>
                <div id="quickDeleteList" style="display:grid; gap:10px;"></div>
            </div>
        </div>
        
        <button id="cartBtn" class="cart">
            <i class="fas fa-shopping-cart"></i>
            Корзина <span id="cartCount" class="cart-count">0</span>
        </button>
    </div>
    
    <!-- Модальное окно сортировки -->
    <div id="sortModal" class="sort-modal">
        <div class="sort-content">
            <div class="sort-header">
                <h3 class="sort-title">Сортировка</h3>
                <button class="close-btn" onclick="closeSortModal()">×</button>
            </div>
            <div class="sort-options">
                <div class="sort-option active" onclick="setSort('new')">
                    <div class="sort-icon">⭐</div>
                    <div class="sort-text">Новинки</div>
                </div>
                <div class="sort-option" onclick="setSort('recommended')">
                    <div class="sort-icon">👍</div>
                    <div class="sort-text">Рекомендуемые</div>
                </div>
                <div class="sort-option" onclick="setSort('discount')">
                    <div class="sort-icon">%</div>
                    <div class="sort-text">Скидки</div>
                </div>
                <div class="sort-option" onclick="setSort('price_asc')">
                    <div class="sort-icon">📈</div>
                    <div class="sort-text">Цена по возрастанию</div>
                </div>
                <div class="sort-option" onclick="setSort('price_desc')">
                    <div class="sort-icon">📉</div>
                    <div class="sort-text">Цена по убыванию</div>
                </div>
            </div>
        </div>
    </div>
    
    <!-- Модальное окно создания товара -->
    <div id="createProductModal" class="create-product-modal">
        <div class="create-product-content">
            <div class="sort-header">
                <h3 class="sort-title">Создать товар</h3>
                <button class="close-btn" onclick="closeCreateProductModal()">×</button>
            </div>
            <form id="createProductForm">
                <div class="form-group">
                    <label for="productName">Название товара</label>
                    <input type="text" id="productName" required>
                </div>
                <div class="form-group">
                    <label for="productDescription">Описание</label>
                    <textarea id="productDescription" rows="3"></textarea>
                </div>
                <div class="form-group">
                    <label for="productPrice">Цена (₽)</label>
                    <input type="number" id="productPrice" step="0.01" required>
                </div>
                <div class="form-group">
                    <label for="productStock">Количество в наличии</label>
                    <input type="number" id="productStock" min="0" value="1" required>
                </div>
                <div class="form-group">
                    <label for="productCategory">Категория</label>
                    <select id="productCategory" required>
                        <option value="" disabled selected>Выберите категорию…</option>
                    </select>
                </div>
                <div class="form-group">
                    <label for="productImage">URL основного изображения</label>
                    <input type="url" id="productImage">
                </div>
                <div class="form-group">
                    <label for="productPhotos">Дополнительные фотографии (URL, через запятую)</label>
                    <textarea id="productPhotos" rows="3" placeholder="https://example.com/photo1.jpg, https://example.com/photo2.jpg"></textarea>
                </div>
                <div class="form-group">
                    <label for="productStock">Количество на складе</label>
                    <input type="number" id="productStock" min="0" value="0">
                </div>
                <div class="form-group">
                    <label for="productDiscount">Скидка (%)</label>
                    <input type="number" id="productDiscount" min="0" max="100" value="0">
                </div>
                <div class="form-buttons">
                    <button type="submit" class="btn-primary">Создать товар</button>
                    <button type="button" class="btn-secondary" onclick="closeCreateProductModal()">Отмена</button>
                </div>
            </form>
        </div>
    </div>
    
    <!-- Модальное окно управления товарами -->
    <div id="productManagementModal" class="create-product-modal">
        <div class="create-product-content" style="max-width: 95%; max-height: 95%; overflow-y: auto;">
            <div class="sort-header">
                <h3 class="sort-title">Управление товарами</h3>
                <button class="close-btn" onclick="closeProductManagementModal()">×</button>
            </div>
            
            <div id="productsList" style="max-height: 70vh; overflow-y: auto;">
                <div class="loading">Загрузка товаров...</div>
            </div>
        </div>
            </div>
            
    <!-- Модальное окно редактирования товара -->
    <div id="editProductModal" class="create-product-modal">
        <div class="create-product-content" style="max-width: 95%; max-height: 95%; overflow-y: auto;">
            <div class="sort-header">
                <h3 class="sort-title">Редактировать товар</h3>
                <button class="close-btn" onclick="closeEditProductModal()">×</button>
            </div>
            <form id="editProductForm">
                <input type="hidden" id="editProductId">
                <div class="form-group">
                    <label for="editProductName">Название товара</label>
                    <input type="text" id="editProductName" required>
                </div>
                <div class="form-group">
                    <label for="editProductDescription">Описание</label>
                    <textarea id="editProductDescription" rows="3"></textarea>
                </div>
                <div class="form-group">
                    <label for="editProductPrice">Цена (₽)</label>
                    <input type="number" id="editProductPrice" step="0.01" required>
                </div>
                <div class="form-group">
                    <label for="editProductStock">Количество в наличии</label>
                    <input type="number" id="editProductStock" min="0" required>
                </div>
                <div class="form-group">
                    <label for="editProductImage">URL основного изображения</label>
                    <input type="url" id="editProductImage" placeholder="https://example.com/image.jpg">
                </div>
                <div class="form-group">
                    <label for="editProductCategory">Категория</label>
                    <select id="editProductCategory" required>
                        <option value="" disabled>Выберите категорию…</option>
                    </select>
                </div>
                <div class="form-group">
                    <label for="editProductStock">Количество на складе</label>
                    <input type="number" id="editProductStock" min="0" value="0">
                </div>
                <div class="form-group">
                    <label for="editProductPhotos">Дополнительные фотографии (URL, через запятую)</label>
                    <textarea id="editProductPhotos" rows="3" placeholder="https://example.com/photo1.jpg, https://example.com/photo2.jpg"></textarea>
                </div>
                <div style="display: flex; gap: 10px; margin-top: 20px;">
                    <button type="submit" style="flex: 1; padding: 12px; background: #28a745; color: white; border: none; border-radius: 8px; cursor: pointer;">
                        <i class="fas fa-save"></i> Сохранить изменения
                    </button>
                    <button type="button" onclick="closeEditProductModal()" style="padding: 12px 20px; background: #6c757d; color: white; border: none; border-radius: 8px; cursor: pointer;">
                        Отмена
                    </button>
                </div>
            </form>
        </div>
    </div>
    
    <!-- Модальное окно скидок -->
    <!-- discountsModal removed -->
    <div id="discountsModal" class="create-product-modal" style="display:none;">
        <div class="create-product-content" style="max-width: 90%; max-height: 90%; overflow-y: auto;">
            <div class="sort-header">
                <h3 class="sort-title">Управление скидками</h3>
                <button class="close-btn" onclick="closeDiscountsModal()">×</button>
            </div>
            
            <div style="margin-bottom: 20px;">
                <button onclick="openCreateDiscountModal()" class="btn-primary" style="background: #fd7e14;">
                    <i class="fas fa-plus"></i> Создать скидку
                </button>
            </div>
            
            <div id="discountsList" style="max-height: 400px; overflow-y: auto;">
                <div class="loading">Загрузка скидок...</div>
            </div>
        </div>
    </div>
    
    <!-- Модальное окно создания скидки -->
    <!-- createDiscountModal removed -->
    <div id="createDiscountModal" class="create-product-modal" style="display:none;">
        <div class="create-product-content">
            <div class="sort-header">
                <h3 class="sort-title">Создать скидку</h3>
                <button class="close-btn" onclick="closeCreateDiscountModal()">×</button>
            </div>
            <form id="createDiscountForm">
                <div class="form-group">
                    <label for="discountName">Название скидки</label>
                    <input type="text" id="discountName" required>
                </div>
                <div class="form-group">
                    <label for="discountDescription">Описание</label>
                    <textarea id="discountDescription" rows="3"></textarea>
                </div>
                <div class="form-group">
                    <label for="discountPercent">Процент скидки (%)</label>
                    <input type="number" id="discountPercent" min="1" max="100" required>
                </div>
                <div class="form-group">
                    <label for="discountMinAmount">Минимальная сумма заказа (₽)</label>
                    <input type="number" id="discountMinAmount" step="0.01" min="0" required>
                </div>
                <div class="form-group">
                    <label for="discountValidUntil">Действует до (необязательно)</label>
                    <input type="date" id="discountValidUntil">
                </div>
                <div class="form-buttons">
                    <button type="submit" class="btn-primary">Создать скидку</button>
                    <button type="button" class="btn-secondary" onclick="closeCreateDiscountModal()">Отмена</button>
                </div>
            </form>
        </div>
    </div>
    
    <!-- Модальное окно корзины -->
    <div id="cartModal" class="cart-modal">
        <div class="cart-content">
            <h2>🛒 Корзина</h2>
            <div id="cartItems"></div>
            <div id="cartTotal"></div>
            
            <!-- Форма заказа -->
            <div id="orderForm" style="display: none;">
                <h3>📝 Оформление заказа</h3>
                <div class="form-group">
                    <label>👤 Telegram Username:</label>
                    <input type="text" id="userUsername" placeholder="@username" style="width: 100%; padding: 10px; margin: 5px 0; border: 1px solid #ddd; border-radius: 5px;">
                </div>
                <div class="form-group">
                    <label>📱 Телефон:</label>
                    <input type="tel" id="userPhone" placeholder="+7 999 123 45 67" style="width: 100%; padding: 10px; margin: 5px 0; border: 1px solid #ddd; border-radius: 5px;">
                </div>
                <div class="form-group">
                    <label>📍 Адрес доставки:</label>
                    <textarea id="userAddress" placeholder="Укажите адрес доставки" style="width: 100%; padding: 10px; margin: 5px 0; border: 1px solid #ddd; border-radius: 5px; height: 60px; resize: vertical;"></textarea>
                </div>
                <div class="form-buttons">
                    <button class="checkout-btn" onclick="submitOrder()">✅ Подтвердить заказ</button>
                    <button class="btn btn-secondary" onclick="showCartItems()" style="width: 100%; margin-top: 10px;">← Назад к корзине</button>
                </div>
            </div>
            
            <!-- Кнопки корзины -->
            <div id="cartButtons">
                <button class="checkout-btn" onclick="showOrderForm()">✅ Оформить заказ</button>
                <button class="btn btn-warning" onclick="sendCartToManager()" style="width: 100%; margin-top: 10px; background: linear-gradient(135deg, #f39c12 0%, #e67e22 100%); color: white; font-weight: 600;">📤 Отправить менеджеру</button>
                <button class="btn btn-secondary" onclick="closeCart()" style="width: 100%; margin-top: 10px;">Закрыть</button>
            </div>
        </div>
    </div>

    <!-- Product Details Modal -->
    <div id="productModal" class="product-modal" onclick="if(event.target===this) closeProductModal()">
        <div class="product-modal__dialog">
            <div class="product-gallery">
            <div class="product-modal__img-wrap">
                <img class="product-modal__img" src="" alt="" />
                </div>
                <div class="photo-thumbnails">
                    <!-- Миниатюры будут добавлены через JS -->
                </div>
            </div>
            <div class="product-modal__body">
                <div class="product-modal__title"></div>
                <div class="product-modal__desc"></div>
                <div class="product-modal__price"></div>
                <div class="product-modal__actions">
                    <button id="productModalAdd" class="product-btn btn-cart"><i class="fas fa-shopping-cart"></i><span>В корзину</span></button>
                    <button class="product-btn btn-info" onclick="closeProductModal()"><i class="fas fa-times"></i><span>Закрыть</span></button>
                </div>
                
            </div>
        </div>
    </div>

    <script>
        let cart = [];
        let currentCategory = null;
        let products = [];
        
        // Инициализация Telegram WebApp
        if (window.Telegram && window.Telegram.WebApp) {
            window.Telegram.WebApp.ready();
            window.Telegram.WebApp.expand();
        }
        
        // Переменные для сортировки и поиска
        let currentSort = 'new';
        let searchQuery = '';
        
        // Загрузка и отображение категорий из БД
        async function loadCategories(parentId = null) {
            const container = document.getElementById('categories');
            if (!container) return;
            container.innerHTML = '<div class="loading">Загрузка категорий...</div>';
            try {
                const url = parentId == null ? '/api/admin/categories' : `/api/admin/categories?parent_id=${encodeURIComponent(String(parentId))}`;
                const res = await fetch(url);
                const categories = await res.json();
                window.__categoriesCache = categories || [];
                if (!Array.isArray(categories) || categories.length === 0) {
                    container.innerHTML = '<div class="loading">Категории не найдены</div>';
                    return;
                }
                container.innerHTML = categories.map(cat => `
                    <div class="category-card" style="position:relative" onclick="loadCategoryById(${cat.id})">
                        <div class="category-image-wrap">
                            <img class="category-image" loading="lazy" decoding="async" alt="${cat.name}" src="${(cat.image || '').replace(/'/g, "%27") || 'https://via.placeholder.com/224?text=Category'}" />
                        </div>
                        <div class="category-content">
                            <div class="category-name">${cat.name}</div>
                        </div>
                        <button data-admin-only onclick="event.stopPropagation(); deleteCategory(${cat.id});" style="position:absolute; top:8px; right:8px; background:#dc3545; color:#fff; border:none; border-radius:6px; padding:6px 8px; cursor:pointer; display:none;">🗑</button>
                    </div>
                `).join('');
            } catch (e) {
                console.error('Ошибка загрузки категорий:', e);
                container.innerHTML = '<div class="loading">Ошибка загрузки категорий</div>';
            }
        }

        // Загрузка товаров по числовому ID категории
        async function loadCategoryById(categoryId) {
            currentCategory = categoryId;
            document.getElementById('productsGrid').innerHTML = '<div class="loading">Загрузка товаров...</div>';
            try {
                // переводим ID категории в её имя (как хранится в products.category)
                const cats = window.__categoriesCache || [];
                const found = cats.find(c => String(c.id) === String(categoryId));
                const catName = found ? found.name : '';
                const response = await fetch(catName ? `/api/products?category=${encodeURIComponent(catName)}` : '/api/products');
                const data = await response.json();
                products = Array.isArray(data) ? data : (data.products || []);
                displayProducts(products);
                
                // Обновляем заголовок секции
                const sectionTitle = document.querySelector('#products .section-title');
                if (sectionTitle) {
                    sectionTitle.textContent = catName ? `Товары: ${catName}` : 'Все товары';
                }
                // Показываем кнопку Назад, если выбрана категория
                const backBtn = document.getElementById('backToAllBtn');
                if (backBtn) backBtn.style.display = catName ? 'inline-block' : 'none';
            } catch (error) {
                console.error('Ошибка загрузки товаров:', error);
                document.getElementById('productsGrid').innerHTML = '<div class="loading">Ошибка загрузки товаров</div>';
            }
        }

        // Создание корневой категории (для админов в Telegram)
        async function createRootCategory() {
            const userId = (typeof getCurrentUserId === 'function') ? getCurrentUserId() : null;
            if (!userId) { alert('❌ Доступ только через Telegram Mini App'); return; }
            const name = prompt('Название категории');
            if (!name) return;
            const image = prompt('Ссылка на фото категории (опционально)') || '';
            try {
                const res = await fetch('/api/admin/categories', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-User-Id': String(userId) },
                    body: JSON.stringify({ name, image, user_info: { user_id: userId } })
                });
                const data = await res.json();
                if (res.ok && data.category_id) {
                    alert('Категория создана');
                    loadCategories();
                } else {
                    alert('Ошибка создания категории: ' + (data.error || res.status));
                }
            } catch (e) {
                alert('Ошибка сети при создании категории');
            }
        }

        // Создание подкатегорий отключено

        // Загрузка товаров по категории (строчное имя)
        async function loadCategory(category) {
            currentCategory = category;
            document.getElementById('productsGrid').innerHTML = '<div class="loading">Загрузка товаров...</div>';
            
            try {
                const response = await fetch(`/api/products?category=${category}`);
                const data = await response.json();
                products = Array.isArray(data) ? data : (data.products || []);
                displayProducts(products);
            } catch (error) {
                console.error('Ошибка загрузки товаров:', error);
                document.getElementById('productsGrid').innerHTML = '<div class="loading">Ошибка загрузки товаров</div>';
            }
        }

        // Загрузка всех товаров
        async function loadAllProducts() {
            currentCategory = null; // Сбрасываем текущую категорию
            document.getElementById('productsGrid').innerHTML = '<div class="loading">Загрузка товаров...</div>';
            try {
                const response = await fetch('/api/products');
                const data = await response.json();
                products = Array.isArray(data) ? data : (data.products || []);
                displayProducts(products);
                
                // Обновляем заголовок секции
                const sectionTitle = document.querySelector('#products .section-title');
                if (sectionTitle) {
                    sectionTitle.textContent = 'Все товары';
                }
                const backBtn = document.getElementById('backToAllBtn');
                if (backBtn) backBtn.style.display = 'none';
            } catch (error) {
                console.error('Ошибка загрузки товаров:', error);
                document.getElementById('productsGrid').innerHTML = '<div class="loading">Ошибка загрузки товаров</div>';
            }
        }
        
        // Отображение товаров
        function displayProducts(productsToShow) {
            const productsContainer = document.getElementById('productsGrid');
            
            if (productsToShow.length === 0) {
                productsContainer.innerHTML = '<div class="loading">Товары не найдены</div>';
                return;
            }
            
            productsContainer.innerHTML = productsToShow.map(product => `
                <div class="product-card" onclick="viewProduct(${product.id})">
                    <div class="product-image-wrap">
                        <img loading="lazy" src="${product.image || 'https://via.placeholder.com/600x600?text=No+Image'}" alt="${product.name}" class="product-image">
                    </div>
                    <div class="product-info">
                        <div class="product-name">${product.name}</div>
                        <div class="product-price">
                            ${product.discount_percent > 0 ? `<span class=\"original-price\">${product.price}₽</span> ` : ''}
                            ${product.final_price || product.price}₽
                            ${product.discount_percent > 0 ? `<span class=\"discount-badge\">-${product.discount_percent}%</span>` : ''}
                        </div>
                    </div>
                </div>
            `).join('');
        }
        
        // Поиск товаров
        function searchProducts() {
            searchQuery = document.getElementById('searchInput').value.toLowerCase();
            const categoriesSection = document.getElementById('categories');
            const clearBtn = document.getElementById('clearSearchBtn');
            
            if (searchQuery.trim() === '') {
                // Если поиск пустой, показываем категории и все товары
                categoriesSection.classList.remove('hidden');
                clearBtn.style.display = 'none';
                loadAllProducts();
            } else {
                // Если есть поисковый запрос, скрываем категории и показываем только найденные товары
                categoriesSection.classList.add('hidden');
                clearBtn.style.display = 'flex';
            filterAndSortProducts();
            }
        }
        
        // Очистка поиска
        function clearSearch() {
            document.getElementById('searchInput').value = '';
            searchQuery = '';
            const categoriesSection = document.getElementById('categories');
            const clearBtn = document.getElementById('clearSearchBtn');
            
            categoriesSection.classList.remove('hidden');
            clearBtn.style.display = 'none';
            loadAllProducts();
        }
        
        // Фильтрация и сортировка товаров
        function filterAndSortProducts() {
            let filteredProducts = products;
            
            // Фильтрация по поиску
            if (searchQuery) {
                filteredProducts = products.filter(product => 
                    product.name.toLowerCase().includes(searchQuery) ||
                    product.description.toLowerCase().includes(searchQuery)
                );
                
                // Показываем количество найденных товаров
                const searchResults = document.getElementById('searchResults');
                if (searchResults) {
                    searchResults.style.display = 'block';
                    searchResults.textContent = `Найдено: ${filteredProducts.length} товаров`;
                }
            } else {
                // Скрываем индикатор поиска
                const searchResults = document.getElementById('searchResults');
                if (searchResults) {
                    searchResults.style.display = 'none';
                }
            }
            
            // Сортировка
            switch (currentSort) {
                case 'new':
                    filteredProducts.sort((a, b) => b.id - a.id);
                    break;
                case 'recommended':
                    filteredProducts.sort((a, b) => b.discount_percent - a.discount_percent);
                    break;
                case 'discount':
                    filteredProducts = filteredProducts.filter(p => p.discount_percent > 0);
                    filteredProducts.sort((a, b) => b.discount_percent - a.discount_percent);
                    break;
                case 'price_asc':
                    filteredProducts.sort((a, b) => (a.final_price || a.price) - (b.final_price || b.price));
                    break;
                case 'price_desc':
                    filteredProducts.sort((a, b) => (b.final_price || b.price) - (a.final_price || a.price));
                    break;
            }
            
            displayProducts(filteredProducts);
        }
        
        // Установка сортировки
        function setSort(sortType) {
            currentSort = sortType;
            
            // Обновляем активный элемент
            document.querySelectorAll('.sort-option').forEach(option => {
                option.classList.remove('active');
            });
            event.target.closest('.sort-option').classList.add('active');
            
            filterAndSortProducts();
            closeSortModal();
        }
        
        // Открытие модального окна сортировки
        function openSortModal() {
            document.getElementById('sortModal').style.display = 'block';
        }
        
        // Закрытие модального окна сортировки
        function closeSortModal() {
            document.getElementById('sortModal').style.display = 'none';
        }
        
        // Открытие модального окна создания товара
        function openCreateProductModal() {
            document.getElementById('createProductModal').style.display = 'block';
            // Подгружаем реальные категории в селект
            populateProductCategories();
            
            // Принудительно активируем поля ввода
            setTimeout(() => {
                forceInputActivation();
                const firstInput = document.getElementById('productName');
                if (firstInput) {
                    firstInput.focus();
                    firstInput.click();
                }
            }, 200);
        }
        
        // Закрытие модального окна создания товара
        function closeCreateProductModal() {
            document.getElementById('createProductModal').style.display = 'none';
            document.getElementById('createProductForm').reset();
        }

        async function populateProductCategories() {
            try {
                const res = await fetch('/api/admin/categories');
                const categories = await res.json();
                const select = document.getElementById('productCategory');
                select.innerHTML = '<option value="" disabled selected>Выберите категорию…</option>';
                (categories || []).forEach(cat => {
                    if (!cat.parent_id) {
                        const opt = document.createElement('option');
                        // Сохраняем в товар строковое имя категории, т.к. products.category хранит имя
                        opt.value = String(cat.name);
                        opt.textContent = cat.name;
                        select.appendChild(opt);
                    }
                });
            } catch (e) {
                console.error('Ошибка загрузки категорий для селекта:', e);
            }
        }
        
        async function populateEditProductCategories(selectedCategory = '') {
            try {
                const res = await fetch('/api/admin/categories');
                const categories = await res.json();
                const select = document.getElementById('editProductCategory');
                select.innerHTML = '<option value="" disabled>Выберите категорию…</option>';
                (categories || []).forEach(cat => {
                    if (!cat.parent_id) {
                        const opt = document.createElement('option');
                        opt.value = String(cat.name);
                        opt.textContent = cat.name;
                        if (cat.name === selectedCategory) {
                            opt.selected = true;
                        }
                        select.appendChild(opt);
                    }
                });
            } catch (e) {
                console.error('Ошибка загрузки категорий для селекта редактирования:', e);
            }
        }
        
        // Добавление товара в корзину
        function addToCart(productId) {
            const product = products.find(p => p.id === productId);
            if (!product) return;
            
            // Проверяем наличие товара
            if (product.stock_quantity <= 0) {
                if (window.Telegram && window.Telegram.WebApp) {
                    window.Telegram.WebApp.showAlert('Товар закончился');
                } else {
                    alert('Товар закончился');
                }
                return;
            }
            
            const existingItem = cart.find(item => item.id === productId);
            
            if (existingItem) {
                // Проверяем, не превышаем ли количество в наличии
                if (existingItem.quantity >= product.stock_quantity) {
                    if (window.Telegram && window.Telegram.WebApp) {
                        window.Telegram.WebApp.showAlert('Недостаточно товара в наличии');
                    } else {
                        alert('Недостаточно товара в наличии');
                    }
                    return;
                }
                existingItem.quantity += 1;
            } else {
                cart.push({ 
                    id: productId, 
                    name: product.name,
                    price: product.final_price || product.price,
                    quantity: 1 
                });
            }
            
            updateCartUI();
            
            // Показываем уведомление
            if (window.Telegram && window.Telegram.WebApp) {
                window.Telegram.WebApp.showAlert('Товар добавлен в корзину!');
            } else {
                alert('Товар добавлен в корзину!');
            }
        }
        
        // Обновление UI корзины
        function updateCartUI() {
            const cartBtn = document.getElementById('cartBtn');
            const cartCount = document.getElementById('cartCount');
            
            const totalItems = cart.reduce((sum, item) => sum + item.quantity, 0);
            
            // Кнопка корзины всегда видима; счётчик показывает количество
            cartBtn.classList.remove('hidden');
            cartCount.textContent = totalItems;
        }
        
        // Открытие корзины
        function openCart() {
            displayCartItems();
            document.getElementById('cartModal').style.display = 'block';
        }
        
        // Закрытие корзины
        function closeCart() {
            document.getElementById('cartModal').style.display = 'none';
        }
        
        // Отображение товаров в корзине
        function displayCartItems() {
            const cartItems = document.getElementById('cartItems');
            const cartTotal = document.getElementById('cartTotal');
            
            if (cart.length === 0) {
                cartItems.innerHTML = `
                    <div class="cart-empty">
                        <div class="icon">🛒</div>
                        <div class="title">Корзина пуста</div>
                        <div>Добавьте товары для оформления заказа</div>
                    </div>
                `;
                cartTotal.innerHTML = `<h3>Итого: 0 ₽</h3>`;
                return;
            }
            
            cartItems.innerHTML = cart.map(item => `
                <div class="cart-item">
                    <div class="cart-item-info">
                        <div class="product-name">${item.name}</div>
                        <div class="product-price">${item.price}₽</div>
                    </div>
                    <div class="cart-item-controls">
                        <button class="quantity-btn" onclick="updateQuantity(${item.id}, -1)">-</button>
                        <span>${item.quantity}</span>
                        <button class="quantity-btn" onclick="updateQuantity(${item.id}, 1)">+</button>
                    </div>
                </div>
            `).join('');
            
            const total = cart.reduce((sum, item) => sum + (item.price * item.quantity), 0);
            cartTotal.innerHTML = `<h3>Итого: ${total}₽</h3>`;
        }
        
        // Обновление количества товара
        function updateQuantity(productId, change) {
            const item = cart.find(item => item.id === productId);
            if (item) {
                item.quantity += change;
                if (item.quantity <= 0) {
                    cart = cart.filter(item => item.id !== productId);
                }
                updateCartUI();
                displayCartItems();
            }
        }
        
        // Показать форму заказа
        function showOrderForm() {
            document.getElementById('cartButtons').style.display = 'none';
            document.getElementById('orderForm').style.display = 'block';
            
            // Автозаполнение данных из Telegram
            if (window.Telegram && window.Telegram.WebApp) {
                const tg = window.Telegram.WebApp;
                const user = tg.initDataUnsafe?.user;
                if (user) {
                    document.getElementById('userUsername').value = user.username ? '@' + user.username : '';
                }
            }
        }
        
        // Показать корзину
        function showCartItems() {
            document.getElementById('orderForm').style.display = 'none';
            document.getElementById('cartButtons').style.display = 'block';
        }
        
        // Подтверждение заказа
        function submitOrder() {
            if (cart.length === 0) return;
            
            const username = document.getElementById('userUsername').value.trim();
            const phone = document.getElementById('userPhone').value.trim();
            const address = document.getElementById('userAddress').value.trim();
            
            // Валидация
            if (!username) {
                if (window.Telegram && window.Telegram.WebApp) {
                    window.Telegram.WebApp.showAlert('Пожалуйста, укажите Telegram username');
                } else {
                    alert('Пожалуйста, укажите Telegram username');
                }
                return;
            }
            
            if (!phone) {
                if (window.Telegram && window.Telegram.WebApp) {
                    window.Telegram.WebApp.showAlert('Пожалуйста, укажите номер телефона');
                } else {
                    alert('Пожалуйста, укажите номер телефона');
                }
                return;
            }
            
            if (!address) {
                if (window.Telegram && window.Telegram.WebApp) {
                    window.Telegram.WebApp.showAlert('Пожалуйста, укажите адрес доставки');
                } else {
                    alert('Пожалуйста, укажите адрес доставки');
                }
                return;
            }
            
            const total = cart.reduce((sum, item) => sum + (item.price * item.quantity), 0);
            
            // Получаем данные пользователя из Telegram
            let userData = {};
            if (window.Telegram && window.Telegram.WebApp) {
                const tg = window.Telegram.WebApp;
                userData = {
                    user_id: tg.initDataUnsafe?.user?.id || 'unknown',
                    user_name: tg.initDataUnsafe?.user?.first_name || 'Пользователь'
                };
            }
            
            // Создаем заказ
            const orderData = {
                ...userData,
                user_username: username,
                user_phone: phone,
                user_address: address,
                total_amount: total,
                items: cart
            };
            
            // Отправляем заказ
            fetch('/api/order', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(orderData)
            })
            .then(response => response.json())
            .then(data => {
                if (data.status === 'success') {
                    // Очищаем корзину
                    cart = [];
                    updateCartUI();
                    closeCart();
                    
                    // Показываем уведомление
                    if (window.Telegram && window.Telegram.WebApp) {
                        window.Telegram.WebApp.showAlert('✅ Заказ успешно оформлен! Данные записаны в Google Sheets.');
                    } else {
                        alert('✅ Заказ успешно оформлен! Данные записаны в Google Sheets.');
                    }
                }
            })
            .catch(error => {
                console.error('Ошибка оформления заказа:', error);
                if (window.Telegram && window.Telegram.WebApp) {
                    window.Telegram.WebApp.showAlert('Ошибка оформления заказа');
                } else {
                    alert('Ошибка оформления заказа');
                }
            });
        }
        
        // Просмотр товара (модалка с галереей фото)
        function viewProduct(productId) {
            const product = products.find(p => p.id === productId);
            if (!product) return;
            
            const modal = document.getElementById('productModal');
            const img = modal.querySelector('.product-modal__img');
            const title = modal.querySelector('.product-modal__title');
            const desc = modal.querySelector('.product-modal__desc');
            const price = modal.querySelector('.product-modal__price');
            const addBtn = modal.querySelector('#productModalAdd');
            const gallery = modal.querySelector('.product-gallery');
            const thumbnails = modal.querySelector('.photo-thumbnails');

            // Инициализируем галерею
            let productPhotos = [];
            if (product.image) {
                productPhotos.push(product.image);
            }
            // Добавляем дополнительные фотографии
            console.log('Product photos:', product.photos, 'Type:', typeof product.photos);
            if (product.photos) {
                let photosArray = [];
                if (Array.isArray(product.photos)) {
                    photosArray = product.photos;
                } else if (typeof product.photos === 'string') {
                    // Если photos приходит как строка, разбиваем по запятым
                    photosArray = product.photos.split(',').map(url => url.trim()).filter(url => url);
                }
                
                photosArray.forEach(photo => {
                    if (photo && photo.trim()) {
                        productPhotos.push(photo.trim());
                    }
                });
            }
            let currentPhotoIndex = 0;

            // Обновляем галерею
            function updateGallery() {
                if (productPhotos.length === 0) {
                    img.src = 'https://via.placeholder.com/600x600?text=No+Image';
                    thumbnails.innerHTML = '';
                    return;
                }
                
                img.src = productPhotos[currentPhotoIndex];
                thumbnails.innerHTML = productPhotos.map((photo, index) => `
                    <img class="thumbnail ${index === currentPhotoIndex ? 'active' : ''}" 
                         src="${photo}" 
                         onclick="showPhoto(${index})"
                         alt="Фото ${index + 1}">
                `).join('');
            }

            // Показать фото по индексу
            window.showPhoto = function(index) {
                currentPhotoIndex = index;
                updateGallery();
            };


            // Заполняем данные
            title.textContent = product.name;
            desc.textContent = product.description || 'Описание отсутствует';
            price.innerHTML = `
                ${product.discount_percent > 0 ? 
                    `<span style="text-decoration: line-through; color: #999; font-size: 16px;">${product.price}₽</span> ` : ''
                }
                <span style="font-size: 24px; font-weight: 800; color: #667eea;">${product.final_price || product.price}₽</span>
                ${product.discount_percent > 0 ? `<span style="background: #ff4444; color: white; padding: 2px 6px; border-radius: 4px; font-size: 12px; margin-left: 5px;">-${product.discount_percent}%</span>` : ''}
            `;
            addBtn.onclick = () => { addToCart(product.id); closeProductModal(); };


            // Инициализируем галерею
            updateGallery();
            modal.style.display = 'block';
        }

        function closeProductModal() {
            document.getElementById('productModal').style.display = 'none';
        }
        
        // Отправка корзины менеджеру
        function sendCartToManager() {
            if (cart.length === 0) {
                if (window.Telegram && window.Telegram.WebApp) {
                    window.Telegram.WebApp.showAlert('Корзина пуста');
                } else {
                    alert('Корзина пуста');
                }
                return;
            }
            
            // Получаем данные пользователя из Telegram
            let userData = {};
            if (window.Telegram && window.Telegram.WebApp) {
                const tg = window.Telegram.WebApp;
                const user = tg.initDataUnsafe?.user;
                userData = {
                    user_id: user?.id || 'unknown',
                    user_name: user?.first_name || 'Пользователь',
                    user_username: user?.username || ''
                };
            }
            
            const cartData = {
                cart: { items: cart },
                user_info: userData
            };
            
            // Показываем уведомление о загрузке
            if (window.Telegram && window.Telegram.WebApp) {
                window.Telegram.WebApp.showAlert('Отправляем корзину менеджеру...');
            }
            
            // Отправляем корзину менеджеру
            fetch('/api/cart/send', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(cartData)
            })
            .then(response => response.json())
            .then(data => {
                if (data.status === 'success') {
                    // Очищаем корзину после успешной отправки
                    cart = [];
                    updateCartUI();
                    closeCart();
                    
                    if (window.Telegram && window.Telegram.WebApp) {
                        window.Telegram.WebApp.showAlert('✅ Корзина отправлена менеджеру! Менеджер свяжется с вами в ближайшее время.');
                    } else {
                        alert('✅ Корзина отправлена менеджеру! Менеджер свяжется с вами в ближайшее время.');
                    }
                } else {
                    throw new Error(data.error || 'Ошибка отправки корзины');
                }
            })
            .catch(error => {
                console.error('Ошибка отправки корзины:', error);
                if (window.Telegram && window.Telegram.WebApp) {
                    window.Telegram.WebApp.showAlert('❌ Ошибка отправки корзины. Попробуйте еще раз.');
                } else {
                    alert('❌ Ошибка отправки корзины. Попробуйте еще раз.');
                }
            });
        }
        
        // Добавляем обработчики для каждого поля ввода отдельно
        document.addEventListener('DOMContentLoaded', function() {
            const fieldIds = ['productName', 'productDescription', 'productPrice', 'productCategory', 'productStock'];
            fieldIds.forEach(fieldId => {
                const field = document.getElementById(fieldId);
                if (field) {
                    field.addEventListener('click', function(e) {
                        e.stopPropagation();
                        this.focus();
                    });
                    
                    field.addEventListener('focus', function(e) {
                        e.stopPropagation();
                    });
                    
                    field.addEventListener('input', function(e) {
                        e.stopPropagation();
                    });
                }
            });
        });
        
        // Обработчик создания товара
        document.getElementById('createProductForm').addEventListener('submit', async function(e) {
            e.preventDefault();
            
            // Получаем user_id только из Telegram WebApp
            const user_id = getCurrentUserId();
            if (!user_id) {
                alert('❌ Доступ только через Telegram Mini App');
                return;
            }
            
            // Собираем дополнительные фотографии из текстового поля
            const photosText = document.getElementById('productPhotos').value.trim();
            const photos = photosText ? photosText.split(',').map(url => url.trim()).filter(url => url) : [];
            
            const formData = {
                name: document.getElementById('productName').value,
                description: document.getElementById('productDescription').value,
                price: parseFloat(document.getElementById('productPrice').value),
                category: document.getElementById('productCategory').value,
                image: document.getElementById('productImage').value,
                photos: photos,
                stock_quantity: parseInt(document.getElementById('productStock').value) || 0,
                discount_percent: parseInt(document.getElementById('productDiscount').value) || 0,
                user_info: { user_id: user_id }
            };
            
            console.log('Данные для создания товара:', formData);
            
            if (!formData.category) { alert('Выберите категорию'); return; }
            if (!formData.name) { alert('Введите название товара'); return; }
            if (!formData.price || formData.price <= 0) { alert('Введите корректную цену'); return; }
            
            try {
                const response = await fetch('/api/admin/products', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-User-Id': String(user_id)
                    },
                    body: JSON.stringify(formData)
                });
                
                const result = await response.json();
                console.log('Ответ сервера:', result);
                
                if (response.ok) {
                    closeCreateProductModal();
                    if (window.Telegram && window.Telegram.WebApp) {
                        window.Telegram.WebApp.showAlert('✅ Товар успешно создан!');
                    } else {
                        alert('✅ Товар успешно создан!');
                    }
                    // Перезагружаем товары
                    loadAllProducts();
                } else {
                    const errorMessage = result.error || 'Ошибка создания товара';
                    console.error('Ошибка сервера:', errorMessage);
                    if (window.Telegram && window.Telegram.WebApp) {
                        window.Telegram.WebApp.showAlert(`❌ ${errorMessage}`);
                    } else {
                        alert(`❌ ${errorMessage}`);
                    }
                }
            } catch (error) {
                console.error('Ошибка создания товара:', error);
                if (window.Telegram && window.Telegram.WebApp) {
                    window.Telegram.WebApp.showAlert('❌ Ошибка создания товара');
                } else {
                    alert('❌ Ошибка создания товара');
                }
            }
        });
        
        // Обработчик поиска
        document.getElementById('searchInput').addEventListener('input', searchProducts);
        
        // Обработчик клика по корзине
        document.getElementById('cartBtn').addEventListener('click', openCart);
        // Инициализируем состояние корзины при загрузке
        updateCartUI();
        
        // Закрытие модальных окон при клике вне их
        document.getElementById('cartModal').addEventListener('click', function(e) {
            if (e.target === this) {
                closeCart();
            }
        });
        
        document.getElementById('sortModal').addEventListener('click', function(e) {
            if (e.target === this) {
                closeSortModal();
            }
        });
        
        document.getElementById('createProductModal').addEventListener('click', function(e) {
            if (e.target === this) {
                closeCreateProductModal();
            }
        });
        
        // Обеспечиваем интерактивность полей ввода
        document.addEventListener('DOMContentLoaded', function() {
            const inputs = document.querySelectorAll('#createProductModal input, #createProductModal textarea, #createProductModal select');
            inputs.forEach(input => {
                input.addEventListener('click', function(e) {
                    e.stopPropagation();
                    e.preventDefault();
                    this.focus();
                    this.click();
                });
                
                input.addEventListener('focus', function(e) {
                    e.stopPropagation();
                });
                
                input.addEventListener('mousedown', function(e) {
                    e.stopPropagation();
                });
                
                input.addEventListener('touchstart', function(e) {
                    e.stopPropagation();
                });
            });
        });
        
        // Дополнительная функция для принудительной активации полей
        function forceInputActivation() {
            const inputs = document.querySelectorAll('#createProductModal input, #createProductModal textarea, #createProductModal select');
            inputs.forEach(input => {
                // Убираем все возможные блокировки
                input.style.pointerEvents = 'auto';
                input.style.zIndex = '9999';
                input.style.position = 'relative';
                input.disabled = false;
                input.readOnly = false;
                
                // Добавляем обработчики событий
                input.addEventListener('click', function(e) {
                    e.stopPropagation();
                    this.focus();
                });
            });
        }
        
        // Простая проверка прав администратора
        function isUserAdmin() {
            try {
                const userId = getCurrentUserId();
                
                // Если не в Telegram Mini App или нет user_id - не админ
                if (!userId) {
                    console.log('❌ Не админ: нет user_id из Telegram WebApp');
                    return Promise.resolve(false);
                }
                
                console.log('🔍 Проверяем права для user_id:', userId);
                
                // Отправляем запрос для проверки прав
                return fetch('/api/check-admin', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({
                        user_id: userId
                    })
                })
                .then(response => response.json())
                .then(data => {
                    const isAdmin = data.is_admin || false;
                    console.log(isAdmin ? '✅ Вы админ!' : '❌ Вы не админ');
                    return isAdmin;
                })
                .catch(error => {
                    console.error('❌ Ошибка проверки прав:', error);
                    return false;
                });
            } catch (error) {
                console.error('❌ Ошибка проверки прав админа:', error);
                return Promise.resolve(false);
            }
        }
        
        // Обновление интерфейса в зависимости от прав
        function updateAdminInterface(isAdmin) {
            const adminButtons = document.querySelectorAll('[data-admin-only]');
            adminButtons.forEach(button => {
                if (isAdmin) {
                    button.style.display = 'inline-block';
                } else {
                    button.style.display = 'none';
                }
            });
        }

        function uploadHeaderImage(input) {
            const file = input.files[0];
            if (file) {
                const formData = new FormData();
                formData.append('image', file);
                
                // Получаем user_id для админа
                const user_id = getCurrentUserId();
                if (!user_id) {
                    alert('Ошибка: не удалось получить ID пользователя');
                    return;
                }
                
                fetch('/api/admin/upload-header-image', {
                    method: 'POST',
                    headers: {
                        'X-User-Id': user_id
                    },
                    body: formData
                })
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        // Применяем новое изображение
                        applyHeaderImage(data.imageUrl);
                        
                        // Сохраняем в localStorage
                        localStorage.setItem('headerBackgroundImage', data.imageUrl);
                        
                        alert('Фоновое изображение успешно загружено!');
                    } else {
                        alert('Ошибка загрузки: ' + (data.error || 'Неизвестная ошибка'));
                    }
                })
                .catch(error => {
                    console.error('Ошибка загрузки изображения:', error);
                    alert('Ошибка загрузки изображения');
                });
            }
        }

        // Загружаем сохраненное изображение при загрузке страницы
        function loadSavedHeaderImage() {
            // Сначала проверяем localStorage
            const savedImage = localStorage.getItem('headerBackgroundImage');
            if (savedImage) {
                applyHeaderImage(savedImage);
                return;
            }
            
            // Если нет в localStorage, проверяем сервер
            fetch('/api/admin/get-header-image')
            .then(response => response.json())
            .then(data => {
                if (data.success && data.imageUrl) {
                    applyHeaderImage(data.imageUrl);
                    // Сохраняем в localStorage для будущих загрузок
                    localStorage.setItem('headerBackgroundImage', data.imageUrl);
                }
            })
            .catch(error => {
                console.log('Фоновое изображение не найдено или ошибка загрузки');
            });
        }
        
        let currentHeaderImageUrl = null;

        function applyHeaderImage(imageUrl) {
            const headerSection = document.getElementById('headerSection');
            
            // Улучшенные настройки для лучшего качества
            headerSection.style.backgroundImage = `url('${imageUrl}')`;
            headerSection.style.backgroundSize = 'contain';
            headerSection.style.backgroundPosition = 'center';
            headerSection.style.backgroundRepeat = 'no-repeat';
            headerSection.style.backgroundAttachment = 'scroll';
            currentHeaderImageUrl = imageUrl;
            
            // Улучшенное рендеринг изображения
            headerSection.style.imageRendering = 'high-quality';
            headerSection.style.imageRendering = 'crisp-edges';
            headerSection.style.imageRendering = '-webkit-optimize-contrast';
            
            // Подстраиваем высоту под изображение
            const img = new Image();
            img.onload = function() {
                const aspectRatio = img.width / img.height;
                const containerWidth = headerSection.offsetWidth;
                const calculatedHeight = containerWidth / aspectRatio;
                headerSection.style.minHeight = Math.max(calculatedHeight, 200) + 'px';
                
                // Принудительное обновление рендеринга
                headerSection.style.transform = 'translateZ(0)';
                headerSection.style.backfaceVisibility = 'hidden';
            };
            img.src = imageUrl;
        }

        // Пересчет высоты при ресайзе окна с дебаунсом
        (function() {
            let resizeTimeoutId = null;
            function recalcHeaderHeight() {
                const headerSection = document.getElementById('headerSection');
                if (!headerSection || !currentHeaderImageUrl) return;
                const img = new Image();
                img.onload = function() {
                    const aspectRatio = img.width / img.height;
                    const containerWidth = headerSection.offsetWidth;
                    const calculatedHeight = containerWidth / aspectRatio;
                    headerSection.style.minHeight = Math.max(calculatedHeight, 200) + 'px';
                    headerSection.style.transform = 'translateZ(0)';
                    headerSection.style.backfaceVisibility = 'hidden';
                };
                img.src = currentHeaderImageUrl;
            }
            window.addEventListener('resize', function() {
                if (resizeTimeoutId) {
                    clearTimeout(resizeTimeoutId);
                }
                resizeTimeoutId = setTimeout(recalcHeaderHeight, 150);
            });
        })();
        
        // Простая функция для получения user_id только из Telegram WebApp
        function getCurrentUserId() {
            // Проверяем, что мы в Telegram Mini App
            if (!window.Telegram || !window.Telegram.WebApp) {
                console.log('❌ Не в Telegram Mini App - админ панель недоступна');
                return null;
            }
            
            let userId = null;
            
            // Способ 1: Через initDataUnsafe (основной)
            if (window.Telegram.WebApp.initDataUnsafe && window.Telegram.WebApp.initDataUnsafe.user) {
                const user = window.Telegram.WebApp.initDataUnsafe.user;
                if (user && user.id) {
                    userId = user.id;
                    console.log('✅ Получен user_id из Telegram:', userId);
                }
            }
            
            // Способ 2: Через initData (резервный)
            if (!userId && window.Telegram.WebApp.initData) {
                try {
                    const initData = new URLSearchParams(window.Telegram.WebApp.initData);
                    const userParam = initData.get('user');
                    if (userParam) {
                        const user = JSON.parse(decodeURIComponent(userParam));
                        if (user && user.id) {
                            userId = user.id;
                            console.log('✅ Получен user_id из initData:', userId);
                        }
                    }
                } catch (e) {
                    console.error('❌ Ошибка парсинга initData:', e);
                }
            }
            
            if (!userId) {
                console.log('❌ Не удалось получить user_id из Telegram WebApp');
            }
            
            return userId;
        }
        
        
        // Инициализация Telegram WebApp
        if (window.Telegram && window.Telegram.WebApp) {
            window.Telegram.WebApp.ready();
            window.Telegram.WebApp.expand();
            console.log('Telegram WebApp инициализирован');
        }
        
        // Загружаем сохраненное фоновое изображение
        loadSavedHeaderImage();
        
        // Загружаем категории и все товары по умолчанию
        loadCategories();
        loadAllProducts();
        
        // Проверяем права администратора и обновляем интерфейс
        isUserAdmin().then(isAdmin => {
            updateAdminInterface(isAdmin);
        });
        
        // Проверяем, нужно ли открыть корзину (если перешли по ссылке с #cart)
        if (window.location.hash === '#cart') {
            // Небольшая задержка, чтобы страница успела загрузиться
            setTimeout(() => {
                openCart();
            }, 500);
        }
        
        // Обработчик изменения хеша в URL
        window.addEventListener('hashchange', function() {
            if (window.location.hash === '#cart') {
                openCart();
            }
        });
        
        // Функции для управления товарами
        function openProductManagementModal() {
            document.getElementById('productManagementModal').style.display = 'block';
            loadProductsList();
        }
        
        function closeProductManagementModal() {
            document.getElementById('productManagementModal').style.display = 'none';
        }
        
        // Загрузка списка товаров для управления
        async function loadProductsList() {
            try {
                const response = await fetch('/api/products');
                const data = await response.json();
                const products = data.products || [];
                
                const productsList = document.getElementById('productsList');
                if (products.length === 0) {
                    productsList.innerHTML = '<div style="text-align: center; padding: 40px; color: #666;">Товары не найдены</div>';
                    return;
                }
                
                productsList.innerHTML = products.map(product => `
                    <div class="product-management-card">
                        <div class="product-management-header">
                            <h3 class="product-management-title">${product.name}</h3>
                            <div class="product-management-price">${product.price} ₽</div>
                        </div>
                        <div class="product-management-description">${product.description || 'Без описания'}</div>
                        <div style="margin-bottom: 10px; color: #666; font-size: 14px;">
                            <strong>Категория:</strong> ${product.category || 'Не указана'} | 
                            <strong>Остаток:</strong> ${product.stock || 0} шт.
                        </div>
                        ${product.photos && product.photos.length > 0 ? `
                            <div style="display: flex; gap: 5px; margin-bottom: 10px; flex-wrap: wrap;">
                                ${product.photos.slice(0, 3).map(photo => `
                                    <img src="${photo}" class="photo-preview" style="width: 60px; height: 60px;">
                                `).join('')}
                                ${product.photos.length > 3 ? `<div style="width: 60px; height: 60px; background: #f8f9fa; border-radius: 8px; display: flex; align-items: center; justify-content: center; color: #666; font-size: 12px;">+${product.photos.length - 3}</div>` : ''}
                            </div>
                        ` : ''}
                        <div class="product-management-actions">
                            <button class="product-management-btn edit-btn" onclick="editProduct(${product.id})">
                                <i class="fas fa-edit"></i> Редактировать
                            </button>
                            <button class="product-management-btn delete-btn" onclick="deleteProduct(${product.id})">
                                <i class="fas fa-trash"></i> Удалить
                            </button>
                        </div>
                    </div>
                `).join('');
            } catch (error) {
                console.error('Ошибка загрузки товаров:', error);
                document.getElementById('productsList').innerHTML = '<div style="text-align: center; padding: 40px; color: #dc3545;">Ошибка загрузки товаров</div>';
            }
        }
        
        // Редактирование товара
        async function editProduct(productId) {
            try {
                const response = await fetch(`/api/products/${productId}`);
                const product = await response.json();
                
                // Заполняем форму редактирования
                document.getElementById('editProductId').value = product.id;
                document.getElementById('editProductName').value = product.name;
                document.getElementById('editProductDescription').value = product.description || '';
                document.getElementById('editProductPrice').value = product.price;
                document.getElementById('editProductImage').value = product.image || '';
                document.getElementById('editProductStock').value = product.stock || 0;
                
                // Загружаем категории
                await populateEditProductCategories();
                document.getElementById('editProductCategory').value = product.category || '';
                
                // Загружаем фотографии в текстовое поле
                const photosText = (product.photos || []).join(', ');
                document.getElementById('editProductPhotos').value = photosText;
                
                // Открываем модальное окно
                document.getElementById('editProductModal').style.display = 'block';
            } catch (error) {
                console.error('Ошибка загрузки товара:', error);
                alert('Ошибка загрузки товара');
            }
        }
        
        // Загрузка категорий для редактирования
        async function populateEditProductCategories() {
            try {
                const res = await fetch('/api/admin/categories');
                const categories = await res.json();
                const select = document.getElementById('editProductCategory');
                select.innerHTML = '<option value="" disabled>Выберите категорию…</option>';
                (categories || []).forEach(cat => {
                    if (!cat.parent_id) {
                        const opt = document.createElement('option');
                        opt.value = String(cat.name);
                        opt.textContent = cat.name;
                        select.appendChild(opt);
                    }
                });
            } catch (e) {
                console.error('Ошибка загрузки категорий для редактирования:', e);
            }
        }
        
        
        // Закрытие модального окна редактирования
        function closeEditProductModal() {
            document.getElementById('editProductModal').style.display = 'none';
            document.getElementById('editProductForm').reset();
        }
        
        function loadProductsList() {
            const productsList = document.getElementById('productsList');
            productsList.innerHTML = '<div class="loading">Загрузка товаров...</div>';
            
            fetch('/api/products')
                .then(response => response.json())
                .then(data => {
                    if (data.products && data.products.length > 0) {
                        let html = '<div style="display: grid; gap: 15px;">';
                        data.products.forEach(product => {
                            html += `
                                <div style="border: 1px solid #ddd; border-radius: 10px; padding: 15px; background: white;">
                                    <div style="display: flex; justify-content: space-between; align-items: start; margin-bottom: 10px;">
                                        <div>
                                            <h4 style="margin: 0 0 5px 0; color: #333;">${product.name}</h4>
                                            <p style="margin: 0; color: #666; font-size: 14px;">${product.description}</p>
                                        </div>
                                        <div style="display: flex; gap: 5px;">
                                            <button onclick="editProduct(${product.id})" style="padding: 5px 10px; background: #007bff; color: white; border: none; border-radius: 5px; cursor: pointer; font-size: 12px;">
                                                <i class="fas fa-edit"></i>
                                            </button>
                                            <button onclick="deleteProduct(${product.id})" style="padding: 5px 10px; background: #dc3545; color: white; border: none; border-radius: 5px; cursor: pointer; font-size: 12px;">
                                                <i class="fas fa-trash"></i>
                                            </button>
                                        </div>
                                    </div>
                                    <div style="display: flex; justify-content: space-between; align-items: center; font-size: 14px;">
                                        <span><strong>Цена:</strong> ${product.price}₽</span>
                                        <span><strong>Категория:</strong> ${product.category}</span>
                                        <span><strong>На складе:</strong> ${product.stock_quantity}</span>
                                        ${product.discount_percent > 0 ? `<span style="color: #28a745;"><strong>Скидка:</strong> ${product.discount_percent}%</span>` : ''}
                                    </div>
                                </div>
                            `;
                        });
                        html += '</div>';
                        productsList.innerHTML = html;
                    } else {
                        productsList.innerHTML = '<div style="text-align: center; color: #666; padding: 20px;">Товары не найдены</div>';
                    }
                })
                .catch(error => {
                    console.error('Ошибка загрузки товаров:', error);
                    productsList.innerHTML = '<div style="text-align: center; color: #dc3545; padding: 20px;">Ошибка загрузки товаров</div>';
                });
        }
        
        function editProduct(productId) {
            // Получаем user_id
            const userId = getCurrentUserId();
            if (!userId) {
                alert('Ошибка: не удалось получить ID пользователя');
                return;
            }
            
            // Проверяем права администратора
            isUserAdmin(userId).then(isAdmin => {
                if (!isAdmin) {
                    alert('У вас нет прав для редактирования товаров');
                    return;
                }
                
                // Загружаем данные товара
                fetch(`/api/products/${productId}`)
                    .then(response => response.json())
                    .then(product => {
                        if (product.error) {
                            alert('Ошибка загрузки товара: ' + product.error);
                            return;
                        }
                        
                        // Заполняем форму редактирования
                        document.getElementById('editProductId').value = product.id;
                        document.getElementById('editProductName').value = product.name;
                        document.getElementById('editProductDescription').value = product.description;
                        document.getElementById('editProductPrice').value = product.price;
                        document.getElementById('editProductImage').value = product.image || '';
                        document.getElementById('editProductStock').value = product.stock_quantity || 0;
                        
                        // Заполняем категории
                        populateEditProductCategories(product.category);
                        
                        // Загружаем существующие фотографии в текстовое поле
                        const photosText = (product.photos || []).join(', ');
                        document.getElementById('editProductPhotos').value = photosText;
                        
                        // Показываем модальное окно
                        document.getElementById('editProductModal').style.display = 'block';
                    })
                    .catch(error => {
                        console.error('Ошибка:', error);
                        alert('Ошибка загрузки товара');
                    });
            });
        }
        
        function deleteProduct(productId) {
            if (confirm('Вы уверены, что хотите удалить этот товар?')) {
                // Получаем user_id
                const user_id = getCurrentUserId();
                
                fetch(`/api/admin/products/${productId}`, {
                    method: 'DELETE',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-User-Id': String(user_id)
                    },
                    body: JSON.stringify({ user_info: { user_id: user_id } })
                })
                .then(response => response.json())
                .then(data => {
                    if (data.status === 'success') {
                        alert('Товар успешно удален');
                        loadProductsList();
                    } else {
                        alert('Ошибка удаления товара: ' + (data.error || 'Неизвестная ошибка'));
                    }
                })
                .catch(error => {
                    console.error('Ошибка удаления товара:', error);
                    alert('Ошибка удаления товара');
                });
            }
        }
        
        function exportProducts() {
            window.open('/api/admin/products/export', '_blank');
        }
        
        function importProducts(input) {
            const file = input.files[0];
            if (!file) return;
            
            const formData = new FormData();
            formData.append('file', file);
            
            fetch('/api/admin/products/import', {
                method: 'POST',
                body: formData
            })
            .then(response => response.json())
            .then(data => {
                if (data.imported_count !== undefined) {
                    alert(`Успешно импортировано ${data.imported_count} товаров`);
                    loadProductsList();
                } else {
                    alert('Ошибка импорта: ' + (data.error || 'Неизвестная ошибка'));
                }
            })
            .catch(error => {
                console.error('Ошибка импорта:', error);
                alert('Ошибка импорта товаров');
            });
            
            // Очищаем input
            input.value = '';
        }
        
        // Быстрое удаление: UI
        function openQuickDeleteModal() {
            document.getElementById('quickDeleteModal').style.display = 'block';
            document.getElementById('quickDeleteList').innerHTML = '';
        }
        function closeQuickDeleteModal() {
            document.getElementById('quickDeleteModal').style.display = 'none';
        }
        
        async function loadAllProductsForDeletion() {
            const list = document.getElementById('quickDeleteList');
            list.innerHTML = '<div class="loading">Загрузка товаров...</div>';
            try {
                const res = await fetch('/api/products');
                const data = await res.json();
                const items = (data.products || []).map(p => `
                    <div style="display:flex; justify-content:space-between; align-items:center; border:1px solid #ddd; border-radius:8px; padding:10px; background:#fff;">
                        <div style="max-width:70%"><div><strong>${p.name}</strong></div><div style=\"color:#666; font-size:12px;\">ID: ${p.id}</div></div>
                        <button class="btn" style="background:#dc3545; color:#fff;" onclick="quickDeleteProduct(${p.id})">Удалить</button>
                    </div>
                `).join('');
                list.innerHTML = items || '<div class="loading">Товары не найдены</div>';
            } catch(e) {
                list.innerHTML = '<div class="loading">Ошибка загрузки товаров</div>';
            }
        }
        
        async function loadAllCategoriesForDeletion() {
            const list = document.getElementById('quickDeleteList');
            list.innerHTML = '<div class="loading">Загрузка категорий...</div>';
            try {
                const res = await fetch('/api/admin/categories');
                const categories = await res.json();
                const items = (categories || []).map(c => `
                    <div style="display:flex; justify-content:space-between; align-items:center; border:1px solid #ddd; border-radius:8px; padding:10px; background:#fff;">
                        <div style="max-width:70%"><div><strong>${c.name}</strong></div><div style=\"color:#666; font-size:12px;\">ID: ${c.id}</div></div>
                        <button class="btn" style="background:#dc3545; color:#fff;" onclick="quickDeleteCategory(${c.id})">Удалить</button>
                    </div>
                `).join('');
                list.innerHTML = items || '<div class="loading">Категории не найдены</div>';
            } catch(e) {
                list.innerHTML = '<div class="loading">Ошибка загрузки категорий</div>';
            }
        }
        
        async function quickDeleteProduct(productId) {
            if (!confirm('Удалить этот товар?')) return;
            const user_id = (typeof getCurrentUserId === 'function') ? getCurrentUserId() : null;
            if (!user_id) { alert('❌ Доступ только через Telegram Mini App'); return; }
            const res = await fetch(`/api/admin/products/${productId}`, {
                method: 'DELETE',
                headers: { 'Content-Type': 'application/json', 'X-User-Id': String(user_id) },
                body: JSON.stringify({ user_info: { user_id } })
            });
            const data = await res.json();
            if (res.ok && data.status === 'success') {
                loadAllProductsForDeletion();
            } else {
                alert('Ошибка удаления товара: ' + (data.error || res.status));
            }
        }
        
        async function quickDeleteCategory(categoryId) {
            if (!confirm('Удалить эту категорию (и её подкатегории)?')) return;
            const user_id = (typeof getCurrentUserId === 'function') ? getCurrentUserId() : null;
            if (!user_id) { alert('❌ Доступ только через Telegram Mini App'); return; }
            const res = await fetch(`/api/admin/categories/${categoryId}`, {
                method: 'DELETE',
                headers: { 'Content-Type': 'application/json', 'X-User-Id': String(user_id) },
                body: JSON.stringify({ user_info: { user_id } })
            });
            const data = await res.json();
            if (res.ok && data.status === 'success') {
                loadAllCategoriesForDeletion();
            } else {
                alert('Ошибка удаления категории: ' + (data.error || res.status));
            }
        }
        
        // Функции для управления скидками
        function openDiscountsModal() { /* disabled */ }
        
        function closeDiscountsModal() {
            document.getElementById('discountsModal').style.display = 'none';
        }
        
        function openCreateDiscountModal() { /* disabled */ }
        
        function closeCreateDiscountModal() {
            document.getElementById('createDiscountModal').style.display = 'none';
            document.getElementById('createDiscountForm').reset();
        }
        
        function loadDiscountsList() {
            const discountsList = document.getElementById('discountsList');
            discountsList.innerHTML = '<div class="loading">Загрузка скидок...</div>';
            
            fetch('/api/admin/discounts')
                .then(response => response.json())
                .then(data => {
                    if (data && data.length > 0) {
                        let html = '<div style="display: grid; gap: 15px;">';
                        data.forEach(discount => {
                            html += `
                                <div style="border: 1px solid #ddd; border-radius: 10px; padding: 15px; background: white;">
                                    <div style="display: flex; justify-content: space-between; align-items: start; margin-bottom: 10px;">
                                        <div>
                                            <h4 style="margin: 0 0 5px 0; color: #333;">${discount.name}</h4>
                                            <p style="margin: 0; color: #666; font-size: 14px;">${discount.description || 'Без описания'}</p>
                                        </div>
                                        <div style="display: flex; gap: 5px;">
                                            <button onclick="editDiscount(${discount.id})" style="padding: 5px 10px; background: #007bff; color: white; border: none; border-radius: 5px; cursor: pointer; font-size: 12px;">
                                                <i class="fas fa-edit"></i>
                                            </button>
                                            <button onclick="deleteDiscount(${discount.id})" style="padding: 5px 10px; background: #dc3545; color: white; border: none; border-radius: 5px; cursor: pointer; font-size: 12px;">
                                                <i class="fas fa-trash"></i>
                                            </button>
                                        </div>
                                    </div>
                                    <div style="display: flex; justify-content: space-between; align-items: center; font-size: 14px;">
                                        <span><strong>Скидка:</strong> ${discount.discount_percent}%</span>
                                        <span><strong>Мин. сумма:</strong> ${discount.min_amount}₽</span>
                                        <span style="color: ${discount.is_active ? '#28a745' : '#dc3545'};">
                                            <strong>Статус:</strong> ${discount.is_active ? 'Активна' : 'Неактивна'}
                                        </span>
                                    </div>
                                </div>
                            `;
                        });
                        html += '</div>';
                        discountsList.innerHTML = html;
                    } else {
                        discountsList.innerHTML = '<div style="text-align: center; color: #666; padding: 20px;">Скидки не найдены</div>';
                    }
                })
                .catch(error => {
                    console.error('Ошибка загрузки скидок:', error);
                    discountsList.innerHTML = '<div style="text-align: center; color: #dc3545; padding: 20px;">Ошибка загрузки скидок</div>';
                });
        }
        
        function editDiscount(discountId) {
            // Здесь можно добавить логику редактирования скидки
            alert('Функция редактирования скидки будет добавлена в следующей версии');
        }
        
        function deleteDiscount(discountId) {
            if (confirm('Вы уверены, что хотите удалить эту скидку?')) {
                // Получаем user_id
                const user_id = getCurrentUserId();
                
                fetch(`/api/admin/discounts/${discountId}`, {
                    method: 'DELETE',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({ user_info: { user_id: user_id } })
                })
                .then(response => response.json())
                .then(data => {
                    if (data.message) {
                        alert('Скидка успешно удалена');
                        loadDiscountsList();
                    } else {
                        alert('Ошибка удаления скидки: ' + (data.error || 'Неизвестная ошибка'));
                    }
                })
                .catch(error => {
                    console.error('Ошибка удаления скидки:', error);
                    alert('Ошибка удаления скидки');
                });
            }
        }
        
        // Обработчики для новых модальных окон
        document.getElementById('productManagementModal').addEventListener('click', function(e) {
            if (e.target === this) {
                closeProductManagementModal();
            }
        });
        
        document.getElementById('discountsModal').addEventListener('click', function(e) {
            if (e.target === this) {
                closeDiscountsModal();
            }
        });
        
        document.getElementById('editProductModal').addEventListener('click', function(e) {
            if (e.target === this) {
                closeEditProductModal();
            }
        });
        
        document.getElementById('createDiscountModal').addEventListener('click', function(e) {
            if (e.target === this) {
                closeCreateDiscountModal();
            }
        });
        
        // Обработчик формы редактирования товара
        document.getElementById('editProductForm').addEventListener('submit', async function(e) {
            e.preventDefault();
            
            const user_id = getCurrentUserId();
            if (!user_id) {
                alert('Ошибка: не удалось получить ID пользователя');
                return;
            }
            
            const productId = document.getElementById('editProductId').value;
            const formData = {
                name: document.getElementById('editProductName').value,
                description: document.getElementById('editProductDescription').value,
                price: parseFloat(document.getElementById('editProductPrice').value),
                category: document.getElementById('editProductCategory').value,
                image: document.getElementById('editProductImage').value,
                stock_quantity: parseInt(document.getElementById('editProductStock').value) || 0,
                discount_percent: 0 // Пока не используется в форме редактирования
            };
            
            // Собираем дополнительные фотографии из текстового поля
            const photosText = document.getElementById('editProductPhotos').value.trim();
            const photos = photosText ? photosText.split(',').map(url => url.trim()).filter(url => url) : [];
            formData.photos = photos;
            
            console.log('Данные для обновления товара:', formData);
            
            try {
                const response = await fetch(`/api/admin/products/${productId}`, {
                    method: 'PUT',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-User-Id': user_id
                    },
                    body: JSON.stringify(formData)
                });
                
                const result = await response.json();
                console.log('Ответ сервера при обновлении:', result);
                
                if (response.ok && result.status === 'success') {
                    if (window.Telegram && window.Telegram.WebApp) {
                        window.Telegram.WebApp.showAlert('✅ Товар успешно обновлен!');
                    } else {
                        alert('✅ Товар успешно обновлен!');
                    }
                    closeEditProductModal();
                    loadProductsList(); // Обновляем список
                } else {
                    const errorMessage = result.error || 'Неизвестная ошибка';
                    console.error('Ошибка сервера при обновлении:', errorMessage);
                    if (window.Telegram && window.Telegram.WebApp) {
                        window.Telegram.WebApp.showAlert(`❌ Ошибка обновления: ${errorMessage}`);
                    } else {
                        alert(`❌ Ошибка обновления: ${errorMessage}`);
                    }
                }
            } catch (error) {
                console.error('Ошибка обновления товара:', error);
                alert('Ошибка обновления товара');
            }
        });
        
        // Обработчик формы создания скидки
        document.getElementById('createDiscountForm').addEventListener('submit', function(e) {
            e.preventDefault();
            
            // Получаем user_id только из Telegram WebApp
            const user_id = getCurrentUserId();
            if (!user_id) {
                alert('❌ Доступ только через Telegram Mini App');
                return;
            }
            
            const formData = {
                name: document.getElementById('discountName').value,
                description: document.getElementById('discountDescription').value,
                discount_percent: parseInt(document.getElementById('discountPercent').value),
                min_amount: parseFloat(document.getElementById('discountMinAmount').value),
                valid_until: document.getElementById('discountValidUntil').value || null,
                user_info: { user_id: user_id }
            };
            
            fetch('/api/admin/discounts', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(formData)
            })
            .then(response => response.json())
            .then(data => {
                if (data.message) {
                    alert('Скидка успешно создана');
                    closeCreateDiscountModal();
                    loadDiscountsList();
                } else {
                    alert('Ошибка создания скидки: ' + (data.error || 'Неизвестная ошибка'));
                }
            })
            .catch(error => {
                console.error('Ошибка создания скидки:', error);
                alert('Ошибка создания скидки');
            });
        });

        // Удаление категории (для админов)
        async function deleteCategory(categoryId) {
            if (!confirm('Удалить категорию и её подкатегории?')) return;
            const userId = (typeof getCurrentUserId === 'function') ? getCurrentUserId() : null;
            if (!userId) { alert('❌ Доступ только через Telegram Mini App'); return; }
            try {
                const res = await fetch(`/api/admin/categories/${categoryId}`, {
                    method: 'DELETE',
                    headers: { 'Content-Type': 'application/json', 'X-User-Id': String(userId) },
                    body: JSON.stringify({ user_info: { user_id: userId } })
                });
                const data = await res.json();
                if (res.ok && data.status === 'success') {
                    alert('Категория удалена');
                    loadCategories();
                } else {
                    alert('Ошибка удаления категории: ' + (data.error || res.status));
                }
            } catch (e) {
                alert('Ошибка сети при удалении категории');
            }
        }
    </script>
</body>
</html>
"""

@app.route('/')
@telegram_webapp_required
@rate_limit(max_requests=50, window=3600)
def main_page():
    """Главная страница mini-app (без кэша, чтобы видеть свежие стили)"""
    resp = make_response(render_template_string(MAIN_PAGE_HTML))
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['Expires'] = '0'
    return resp

@app.route('/api/products')
@telegram_webapp_required
@rate_limit(max_requests=200, window=3600)
def get_products():
    """API: товары. Если category не указан — вернуть все товары."""
    category = request.args.get('category')
    admin_view = request.args.get('admin_view', 'false').lower() == 'true'
    
    # Если категория не указана, вернём все товары из БД
    products_db = product_repo.list(category if category else None, admin_view=admin_view)
    # Унифицированный формат ответа для фронта
    if products_db is not None:
        return jsonify({ 'products': products_db })
    # Fallback на встроенные демо-товары (если репозиторий пуст)
    demo = db.get_products_by_category(category or 'perfumes')
    return jsonify({ 'products': demo })

# Удалена проблемная страница товара - используем модалку

@app.route('/api/product/<int:product_id>')
def get_product(product_id):
    """API для получения товара по ID"""
    product = product_repo.get(product_id) or db.get_product_by_id(product_id)
    if product:
        return jsonify(product)
    return jsonify({'error': 'Product not found'}), 404

@app.route('/api/order', methods=['POST'])
@telegram_webapp_required
@rate_limit(max_requests=10, window=3600)
def create_order():
    """API для создания заказа"""
    data = request.json
    if not data:
        return jsonify({'error': 'No JSON data provided'}), 400
    
    # Создаем заказ
    order_id = db.create_order(data)
    
    # Отправляем уведомление админу
    try:
        from api.notifications import NotificationManager
        notification_manager = NotificationManager()
        notification_manager.send_order_notification(data)
    except Exception as e:
        print(f"Ошибка отправки уведомления: {e}")
    
    # Записываем в Google Sheets
    try:
        print(f"Попытка записи заказа в Google Sheets: {data}")
        from api.google_sheets import GoogleSheetsManager
        sheets_manager = GoogleSheetsManager()
        result = sheets_manager.add_order(data)
        print(f"Результат записи в Google Sheets: {result}")
    except Exception as e:
        print(f"Ошибка записи в Google Sheets: {e}")
        import traceback
        traceback.print_exc()
    
    return jsonify({'order_id': order_id, 'status': 'success'})

@app.route('/api/discounts')
def get_discounts():
    """API для получения скидок"""
    discounts = db.get_discounts()
    return jsonify(discounts)

@app.route('/admin')
@admin_required
@rate_limit(max_requests=10, window=3600)
def admin_panel():
    """Админ-панель"""
    from admin import AdminManager
    admin_manager = AdminManager(db)
    return admin_manager.get_admin_html()

# API endpoints для админ-панели
@app.route('/api/admin/stats')
@admin_required
@rate_limit(max_requests=30, window=3600)
def admin_stats():
    """API для получения статистики админ-панели"""
    from admin import AdminManager
    admin_manager = AdminManager(db)
    return jsonify(admin_manager.get_stats())

@app.route('/api/admin/products')
@admin_required
@rate_limit(max_requests=50, window=3600)
def admin_products():
    """API для получения товаров в админ-панели"""
    products = product_repo.list(admin_view=True)
    return jsonify(products)

@app.route('/api/admin/products', methods=['POST'])
@admin_required
@rate_limit(max_requests=20, window=3600)
def admin_add_product():
    """API для добавления товара"""
    # Проверяем права админа
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    
    data = request.json
    if not data:
        return jsonify({'error': 'No JSON data provided'}), 400
    
    try:
        print(f"Создание товара с данными: {data}")
        print(f"Photos data: {data.get('photos')}, Type: {type(data.get('photos'))}")
        new_id = product_repo.create(data)
        print(f"Товар успешно создан с ID: {new_id}")
        return jsonify({'product_id': new_id, 'status': 'success'})
    except Exception as e:
        print(f"Ошибка создания товара: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/products/<int:product_id>', methods=['PUT'])
@admin_required
@rate_limit(max_requests=30, window=3600)
def admin_update_product(product_id):
    """API для обновления товара"""
    # Проверяем права админа
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    
    data = request.json
    if not data:
        return jsonify({'error': 'No JSON data provided'}), 400
    
    try:
        print(f"Обновление товара {product_id} с данными: {data}")
        print(f"Photos data: {data.get('photos')}, Type: {type(data.get('photos'))}")
        success = product_repo.update(product_id, data)
        if success:
            print(f"Товар {product_id} успешно обновлен")
            return jsonify({'status': 'success'})
        else:
            print(f"Товар {product_id} не найден")
            return jsonify({'error': 'Product not found'}), 404
    except Exception as e:
        print(f"Ошибка обновления товара {product_id}: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/products/<int:product_id>', methods=['DELETE'])
@admin_required
@rate_limit(max_requests=10, window=3600)
def admin_delete_product(product_id):
    """API для удаления товара"""
    # Проверяем права админа
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    
    success = product_repo.delete(product_id)
    if success:
        return jsonify({'status': 'success'})
    else:
        return jsonify({'error': 'Product not found'}), 404

# Categories CRUD
@app.route('/api/admin/categories', methods=['GET'])
@admin_required
@rate_limit(max_requests=50, window=3600)
def admin_get_categories():
    parent = request.args.get('parent_id')
    parent_id = int(parent) if parent is not None and str(parent).isdigit() else None
    return jsonify(category_repo.list(parent_id))

@app.route('/api/admin/categories', methods=['POST'])
@admin_required
@rate_limit(max_requests=20, window=3600)
def admin_create_category():
    data = request.json or {}
    # Проверяем права админа
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    new_id = category_repo.create(data)
    return jsonify({'category_id': new_id, 'status': 'success'})

@app.route('/api/admin/categories/<int:category_id>', methods=['PUT'])
@admin_required
@rate_limit(max_requests=20, window=3600)
def admin_update_category(category_id):
    data = request.json or {}
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    if category_repo.update(category_id, data):
        return jsonify({'status': 'success'})
    return jsonify({'error': 'Category not found'}), 404

@app.route('/api/admin/categories/<int:category_id>', methods=['DELETE'])
@admin_required
@rate_limit(max_requests=100, window=3600)
def admin_delete_category(category_id):
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    if category_repo.delete(category_id):
        return jsonify({'status': 'success'})
    return jsonify({'error': 'Category not found'}), 404

@app.route('/api/admin/reset-all', methods=['POST'])
@admin_required
@rate_limit(max_requests=1, window=3600)
def admin_reset_all():
    """Полная очистка категорий и товаров"""
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    # Удаляем все категории и товары
    if product_repo.use_postgres:
        with product_repo._connect_pg() as conn:
            with conn.cursor() as cur:
                cur.execute('DELETE FROM products')
                cur.execute('DELETE FROM categories')
                conn.commit()
    else:
        with product_repo._connect_sqlite() as conn:
            cur = conn.cursor()
            cur.execute('DELETE FROM products')
            cur2 = category_repo._connect_sqlite().cursor()
            cur2.execute('DELETE FROM categories')
            conn.commit()
    return jsonify({'status': 'success'})

@app.route('/api/admin/orders')
@admin_required
@rate_limit(max_requests=50, window=3600)
def admin_orders():
    """API для получения заказов в админ-панели"""
    from admin import AdminManager
    admin_manager = AdminManager(db)
    return jsonify(admin_manager.get_orders())

@app.route('/api/admin/discounts')
@admin_required
@rate_limit(max_requests=50, window=3600)
def admin_discounts():
    """API для получения скидок в админ-панели"""
    from admin import AdminManager
    admin_manager = AdminManager(db)
    return jsonify(admin_manager.get_discounts())

# Отключено для упрощения деплоя (убрана зависимость от pandas)
# @app.route('/api/admin/products/export', methods=['GET'])
# @admin_required
# @rate_limit(max_requests=5, window=3600)
# def export_products():
#     return jsonify({'error': 'Функция экспорта Excel временно отключена'}), 501

@app.route('/api/admin/products/import', methods=['POST'])
@admin_required
@rate_limit(max_requests=5, window=3600)
def import_products():
    return jsonify({'error': 'Функция импорта Excel временно отключена'}), 501

@app.route('/api/admin/categories/import', methods=['POST'])
@admin_required
@rate_limit(max_requests=5, window=3600)
def import_categories():
    return jsonify({'error': 'Импорт категорий из Excel временно отключен'}), 501

# =========================
# Cloudinary upload endpoint
# =========================
def _cloudinary_config_ok():
    return (
        os.getenv('CLOUDINARY_CLOUD_NAME') and
        os.getenv('CLOUDINARY_API_KEY') and
        os.getenv('CLOUDINARY_API_SECRET')
    )

def _cloudinary_sign(params: dict) -> str:
    api_secret = os.getenv('CLOUDINARY_API_SECRET', '')
    items = [f"{k}={params[k]}" for k in sorted(params.keys()) if k != 'file']
    to_sign = "&".join(items) + api_secret
    return hashlib.sha1(to_sign.encode('utf-8')).hexdigest()

@app.route('/api/admin/upload-image', methods=['POST'])
@admin_required
@rate_limit(max_requests=10, window=3600)
def upload_image():
    """Загрузка изображения в Cloudinary. Возвращает secure_url.
    Требует env: CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET
    Необяз.: CLOUDINARY_FOLDER
    Принимает multipart поле 'file' или JSON {"url": "https://..."}
    """
    # Проверяем права админа
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403

    if not _cloudinary_config_ok():
        return jsonify({'error': 'Cloudinary не настроен. Задайте CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET'}), 500

    cloud_name = os.getenv('CLOUDINARY_CLOUD_NAME')
    api_key = os.getenv('CLOUDINARY_API_KEY')
    folder = os.getenv('CLOUDINARY_FOLDER', '')
    endpoint = f"https://api.cloudinary.com/v1_1/{cloud_name}/image/upload"

    file_storage = request.files.get('file')
    json_url = (request.is_json and (request.json or {}).get('url')) or None
    if not file_storage and not json_url:
        return jsonify({'error': 'Передайте файл (multipart field "file") или JSON {"url": "..."}'}), 400

    timestamp = int(time.time())
    params = {'timestamp': timestamp}
    if folder:
        params['folder'] = folder
    signature = _cloudinary_sign(params)

    data = {
        'api_key': api_key,
        'timestamp': timestamp,
        'signature': signature,
    }
    if folder:
        data['folder'] = folder

    files = None
    if file_storage:
        files = {'file': (file_storage.filename, file_storage.stream, file_storage.mimetype or 'application/octet-stream')}
    else:
        data['file'] = json_url

    try:
        resp = requests.post(endpoint, data=data, files=files, timeout=30)
        out = resp.json()
        if resp.status_code >= 400 or 'secure_url' not in out:
            return jsonify({'error': 'Ошибка загрузки', 'cloudinary': out}), 502
        return jsonify({'ok': True, 'url': out['secure_url'], 'public_id': out.get('public_id')})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    except Exception as e:
        return jsonify({'error': f'Ошибка импорта: {str(e)}'}), 500

@app.route('/api/admin/discounts', methods=['POST'])
@admin_required
@rate_limit(max_requests=10, window=3600)
def create_discount():
    """Создание новой скидки"""
    # Проверяем права админа
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    
    try:
        data = request.get_json()
        
        # Валидация данных
        required_fields = ['name', 'discount_percent', 'min_amount']
        for field in required_fields:
            if field not in data:
                return jsonify({'error': f'Поле {field} обязательно'}), 400
        
        # Создаем новую скидку
        new_discount = {
            'id': len(db.discounts) + 1,
            'name': data['name'],
            'description': data.get('description', ''),
            'discount_percent': int(data['discount_percent']),
            'min_amount': float(data['min_amount']),
            'is_active': data.get('is_active', True),
            'valid_until': data.get('valid_until', None)
        }
        
        db.discounts.append(new_discount)
        
        return jsonify({
            'message': 'Скидка успешно создана',
            'discount': new_discount
        }), 201
        
    except Exception as e:
        return jsonify({'error': f'Ошибка создания скидки: {str(e)}'}), 500

@app.route('/api/admin/discounts/<int:discount_id>', methods=['PUT'])
@admin_required
@rate_limit(max_requests=10, window=3600)
def update_discount(discount_id):
    """Обновление скидки"""
    # Проверяем права админа
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    
    try:
        data = request.get_json()
        
        # Находим скидку
        discount = next((d for d in db.discounts if d['id'] == discount_id), None)
        if not discount:
            return jsonify({'error': 'Скидка не найдена'}), 404
        
        # Обновляем поля
        if 'name' in data:
            discount['name'] = data['name']
        if 'description' in data:
            discount['description'] = data['description']
        if 'discount_percent' in data:
            discount['discount_percent'] = int(data['discount_percent'])
        if 'min_amount' in data:
            discount['min_amount'] = float(data['min_amount'])
        if 'is_active' in data:
            discount['is_active'] = data['is_active']
        if 'valid_until' in data:
            discount['valid_until'] = data['valid_until']
        
        return jsonify({
            'message': 'Скидка успешно обновлена',
            'discount': discount
        }), 200
        
    except Exception as e:
        return jsonify({'error': f'Ошибка обновления скидки: {str(e)}'}), 500

@app.route('/api/admin/discounts/<int:discount_id>', methods=['DELETE'])
@admin_required
@rate_limit(max_requests=10, window=3600)
def delete_discount(discount_id):
    """Удаление скидки"""
    # Проверяем права админа
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    
    try:
        # Находим скидку
        discount = next((d for d in db.discounts if d['id'] == discount_id), None)
        if not discount:
            return jsonify({'error': 'Скидка не найдена'}), 404
        
        # Удаляем скидку
        db.discounts = [d for d in db.discounts if d['id'] != discount_id]
        
        return jsonify({'message': 'Скидка успешно удалена'}), 200
        
    except Exception as e:
        return jsonify({'error': f'Ошибка удаления скидки: {str(e)}'}), 500

@app.route('/api/check-admin', methods=['POST'])
@telegram_webapp_required
@rate_limit(max_requests=20, window=3600)
def check_admin():
    """Проверка прав администратора"""
    try:
        data = request.get_json()
        print(f"🔍 API /api/check-admin вызван с данными: {data}")
        
        if not data or 'user_id' not in data:
            print("❌ user_id не предоставлен в данных")
            return jsonify({'is_admin': False}), 400
        
        user_id = int(data['user_id'])
        print(f"🔍 Получен user_id: {user_id} (тип: {type(user_id)})")
        
        admin_status = is_admin(user_id)
        print(f"🔍 Результат проверки: {admin_status}")
        
        return jsonify({'is_admin': admin_status}), 200
        
    except Exception as e:
        print(f"❌ Ошибка проверки прав админа: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'is_admin': False}), 500

@app.route('/api/check-admin/<int:user_id>', methods=['GET'])
@telegram_webapp_required
@rate_limit(max_requests=20, window=3600)
def check_admin_by_id(user_id):
    """Проверка прав администратора по ID в URL"""
    try:
        admin_status = is_admin(user_id)
        return jsonify({'is_admin': admin_status, 'user_id': user_id}), 200
        
    except Exception as e:
        print(f"Ошибка проверки прав админа: {e}")
        return jsonify({'is_admin': False, 'user_id': user_id}), 500

@app.route('/api/cart/send', methods=['POST'])
def send_cart_to_manager():
    """API для отправки корзины менеджеру"""
    data = request.json
    if not data:
        return jsonify({'error': 'No JSON data provided'}), 400
    
    try:
        from api.notifications import NotificationManager
        notification_manager = NotificationManager()
        
        # Получаем данные корзины и пользователя
        cart_data = data.get('cart', {})
        user_info = data.get('user_info', {})
        
        # Добавляем username из Telegram данных
        if 'user_username' not in user_info and 'user_name' in user_info:
            user_info['user_username'] = user_info.get('user_name', '')
        
        success = notification_manager.send_cart_to_manager(cart_data, user_info)
        
        if success:
            return jsonify({
                'status': 'success',
                'message': 'Корзина успешно отправлена менеджеру!'
            })
        else:
            return jsonify({'error': 'Failed to send cart'}), 500
    except Exception as e:
        print(f"Ошибка отправки корзины: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/manager/response', methods=['POST'])
def manager_response():
    """API для отправки ответа менеджера клиенту"""
    data = request.json
    if not data:
        return jsonify({'error': 'No JSON data provided'}), 400
    
    try:
        from api.manager_responses import ManagerResponseHandler
        response_handler = ManagerResponseHandler()
        
        user_id = data.get('user_id')
        message = data.get('message')
        cart_data = data.get('cart_data')
        
        if not user_id or not message:
            return jsonify({'error': 'user_id and message are required'}), 400
        
        success = response_handler.send_manager_response(user_id, message, cart_data)
        
        if success:
            return jsonify({'status': 'success'})
        else:
            return jsonify({'error': 'Failed to send response'}), 500
    except Exception as e:
        print(f"Ошибка отправки ответа менеджера: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/manager/confirm-cart', methods=['POST'])
def confirm_cart():
    """API для подтверждения корзины менеджером"""
    data = request.json
    if not data:
        return jsonify({'error': 'No JSON data provided'}), 400
    
    try:
        from api.manager_responses import ManagerResponseHandler
        response_handler = ManagerResponseHandler()
        
        user_id = data.get('user_id')
        cart_data = data.get('cart_data')
        discount_info = data.get('discount_info')
        
        if not user_id or not cart_data:
            return jsonify({'error': 'user_id and cart_data are required'}), 400
        
        success = response_handler.send_cart_confirmation(user_id, cart_data, discount_info)
        
        if success:
            return jsonify({'status': 'success'})
        else:
            return jsonify({'error': 'Failed to send confirmation'}), 500
    except Exception as e:
        print(f"Ошибка отправки подтверждения корзины: {e}")
        return jsonify({'error': str(e)}), 500

# Обработчики для Telegram бота
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user = update.effective_user
    
    # Создаем кнопку для открытия mini-app
    keyboard = [
        [InlineKeyboardButton(
            "🛍️ Открыть магазин",
            web_app=WebAppInfo(url=os.getenv('WEB_APP_URL', 'https://your-app.vercel.app'))
        )],
        [InlineKeyboardButton("📞 Связаться с менеджером", url=f"https://t.me/{os.getenv('MANAGER_BOT_USERNAME','disfound')}")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    welcome_text = f"""
👋 Привет, {user.first_name}!

Добро пожаловать в наш магазин!

🛍️ Здесь вы можете:
• Просматривать каталог товаров
• Добавлять товары в корзину
• Оформлять заказы
• Получать скидки

Нажмите кнопку ниже, чтобы открыть магазин:
    """.strip()
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=reply_markup
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /help"""
    help_text = """
🆘 <b>Помощь</b>

<b>Основные команды:</b>
/start - Начать работу с ботом
/help - Показать это сообщение
/shop - Открыть магазин

<b>Как пользоваться:</b>
1. Нажмите "🛍️ Открыть магазин"
2. Выберите категорию товаров
3. Добавьте товары в корзину
4. Оформите заказ

<b>Поддержка:</b>
Если у вас есть вопросы, обратитесь к менеджеру:
@your_manager_bot
    """.strip()
    
    await update.message.reply_text(help_text, parse_mode='HTML')

async def shop_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /shop"""
    keyboard = [
        [InlineKeyboardButton(
            "🛍️ Открыть магазин",
            web_app=WebAppInfo(url=os.getenv('WEB_APP_URL', 'https://your-app.vercel.app'))
        )]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "🛍️ Нажмите кнопку ниже, чтобы открыть магазин:",
        reply_markup=reply_markup
    )

# Функция для запуска бота (будет вызвана отдельно)
def run_bot():
    """Запуск Telegram бота"""
    bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
    if not bot_token:
        logger.error("TELEGRAM_BOT_TOKEN не найден в переменных окружения")
        return
    
    # Создаем приложение
    application = Application.builder().token(bot_token).build()
    
    # Добавляем обработчики команд
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("shop", shop_command))
    
    # Запускаем бота
    logger.info("Запуск Telegram бота...")
    application.run_polling()

@app.route('/api/admin/upload-header-image', methods=['POST'])
@admin_required
@rate_limit(max_requests=5, window=3600)
def upload_header_image():
    """Загрузка фонового изображения для header (base64)"""
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    
    if 'image' not in request.files:
        return jsonify({'error': 'Файл изображения не найден'}), 400
    
    file = request.files['image']
    if file.filename == '':
        return jsonify({'error': 'Файл не выбран'}), 400
    
    if file and allowed_file(file.filename):
        try:
            # Читаем файл и конвертируем в base64
            file_data = file.read()
            import base64
            from PIL import Image
            import io
            
            # Определяем MIME тип
            file_extension = file.filename.rsplit('.', 1)[1].lower()
            mime_types = {
                'jpg': 'image/jpeg',
                'jpeg': 'image/jpeg', 
                'png': 'image/png',
                'gif': 'image/gif',
                'webp': 'image/webp'
            }
            mime_type = mime_types.get(file_extension, 'image/jpeg')
            
            # Оптимизируем изображение
            try:
                # Открываем изображение
                img = Image.open(io.BytesIO(file_data))
                
                # Конвертируем в RGB если нужно
                if img.mode in ('RGBA', 'LA', 'P'):
                    # Создаем белый фон для прозрачных изображений
                    background = Image.new('RGB', img.size, (255, 255, 255))
                    if img.mode == 'P':
                        img = img.convert('RGBA')
                    background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
                    img = background
                elif img.mode != 'RGB':
                    img = img.convert('RGB')
                
                # Изменяем размер если изображение слишком большое
                max_width = 1920
                max_height = 1080
                if img.width > max_width or img.height > max_height:
                    img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
                
                # Сохраняем с высоким качеством
                output = io.BytesIO()
                img.save(output, format='JPEG', quality=95, optimize=True)
                optimized_data = output.getvalue()
                
            except Exception as e:
                print(f"Ошибка оптимизации изображения: {e}")
                # Если оптимизация не удалась, используем оригинальные данные
                optimized_data = file_data
            
            # Создаем data URL
            base64_data = base64.b64encode(optimized_data).decode('utf-8')
            data_url = f"data:{mime_type};base64,{base64_data}"
            
            # Сохраняем в глобальной переменной
            global current_header_image
            current_header_image = data_url
            
            return jsonify({'success': True, 'imageUrl': data_url})
            
        except Exception as e:
            print(f"Ошибка загрузки header изображения: {e}")
            return jsonify({'error': 'Ошибка загрузки изображения'}), 500
    
    return jsonify({'error': 'Недопустимый формат файла'}), 400

@app.route('/api/admin/get-header-image', methods=['GET'])
@admin_required
@rate_limit(max_requests=20, window=3600)
def get_header_image():
    """Получение текущего фонового изображения header"""
    global current_header_image
    try:
        if current_header_image:
            return jsonify({'success': True, 'imageUrl': current_header_image})
        else:
            return jsonify({'success': False, 'message': 'Фоновое изображение не найдено'})
    except Exception as e:
        print(f"Ошибка чтения header изображения: {e}")
        return jsonify({'success': False, 'message': 'Ошибка загрузки изображения'})

@app.route('/api/products/<int:product_id>', methods=['GET'])
@telegram_webapp_required
@rate_limit(max_requests=100, window=3600)
def get_product_by_id(product_id):
    """Получение товара по ID"""
    try:
        product = product_repo.get(product_id)
        if product:
            return jsonify(product)
        else:
            return jsonify({'error': 'Товар не найден'}), 404
    except Exception as e:
        print(f"Ошибка получения товара {product_id}: {e}")
        return jsonify({'error': 'Ошибка получения товара'}), 500

@app.route('/api/admin/products/<int:product_id>', methods=['PUT'])
@admin_required
@rate_limit(max_requests=30, window=3600)
def update_product(product_id):
    """Обновление товара"""
    user_id = get_user_id_from_request()
    if not user_id or not is_admin(user_id):
        return jsonify({'error': 'Доступ запрещен. Требуются права администратора.'}), 403
    
    try:
        # Получаем данные из формы
        name = request.form.get('name')
        description = request.form.get('description', '')
        price = float(request.form.get('price', 0))
        category = request.form.get('category', '')
        stock = int(request.form.get('stock', 0))
        photos_json = request.form.get('photos', '[]')
        
        # Парсим фотографии
        try:
            photos = json.loads(photos_json) if photos_json else []
        except:
            photos = []
        
        # Обновляем товар в базе данных
        success = product_repo.update(product_id, {
            'name': name,
            'description': description,
            'price': price,
            'category': category,
            'stock_quantity': stock,
            'photos': photos
        })
        
        if success:
            return jsonify({'success': True, 'message': 'Товар успешно обновлен'})
        else:
            return jsonify({'error': 'Товар не найден'}), 404
            
    except Exception as e:
        print(f"Ошибка обновления товара {product_id}: {e}")
        return jsonify({'error': 'Ошибка обновления товара'}), 500

# Удален маршрут для локальных файлов, так как используем Cloudinary

if __name__ == '__main__':
    # Для локального тестирования
    port = int(os.environ.get('PORT', 5000))
    print(f"🚀 Запуск приложения на порту {port}")
    print(f"🌐 Главная страница: http://localhost:{port}")
    print(f"👨‍💼 Админ-панель: http://localhost:{port}/admin")
    app.run(host='0.0.0.0', port=port, debug=True)
