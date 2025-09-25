"""
Модуль админ-панели для управления товарами и заказами
"""
import os
import json
from datetime import datetime
from typing import Dict, List, Optional

class AdminManager:
    def __init__(self, database):
        self.db = database
        self.admin_password = os.getenv('ADMIN_PASSWORD', 'admin123')
    
    def get_admin_html(self) -> str:
        """HTML интерфейс админ-панели"""
        return """
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Админ-панель магазина</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #f5f5f5;
            color: #333;
        }
        
        .container {
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
        }
        
        .header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px;
            border-radius: 10px;
            margin-bottom: 30px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.1);
        }
        
        .header h1 {
            font-size: 28px;
            margin-bottom: 10px;
        }
        
        .tabs {
            display: flex;
            background: white;
            border-radius: 10px;
            overflow: hidden;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            margin-bottom: 30px;
        }
        
        .tab {
            flex: 1;
            padding: 15px 20px;
            background: white;
            border: none;
            cursor: pointer;
            font-size: 16px;
            font-weight: 600;
            transition: all 0.3s;
        }
        
        .tab.active {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }
        
        .tab:hover {
            background: #2980b9;
            color: white;
        }
        
        .tab-content {
            display: none;
            background: white;
            padding: 30px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }
        
        .tab-content.active {
            display: block;
        }
        
        .form-group {
            margin-bottom: 20px;
        }
        
        .form-group label {
            display: block;
            margin-bottom: 5px;
            font-weight: 600;
            color: #555;
        }
        
        .form-group input,
        .form-group select,
        .form-group textarea {
            width: 100%;
            padding: 12px;
            border: 2px solid #ddd;
            border-radius: 8px;
            font-size: 16px;
            transition: border-color 0.3s;
        }
        
        .form-group input:focus,
        .form-group select:focus,
        .form-group textarea:focus {
            outline: none;
            border-color: #667eea;
        }
        
        .btn {
            padding: 12px 24px;
            border: none;
            border-radius: 8px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s;
            margin-right: 10px;
            margin-bottom: 10px;
        }
        
        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }
        
        .btn-primary:hover {
            opacity: 0.9;
            transform: translateY(-1px);
        }
        
        .btn-success {
            background: #27ae60;
            color: white;
        }
        
        .btn-success:hover {
            background: #229954;
        }
        
        .btn-warning {
            background: #f39c12;
            color: white;
        }
        
        .btn-warning:hover {
            background: #e67e22;
        }
        
        .btn-danger {
            background: #e74c3c;
            color: white;
        }
        
        .btn-danger:hover {
            background: #c0392b;
        }
        
        .table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 20px;
        }
        
        .table th,
        .table td {
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #ddd;
        }
        
        .table th {
            background: #f8f9fa;
            font-weight: 600;
            color: #555;
        }
        
        .table tr:hover {
            background: #f8f9fa;
        }
        
        .stats {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }
        
        .stat-card {
            background: white;
            padding: 20px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            text-align: center;
        }
        
        .stat-card h3 {
            font-size: 24px;
            color: #667eea;
            margin-bottom: 10px;
        }
        
        .stat-card p {
            color: #666;
            font-size: 16px;
        }
        
        .file-upload {
            border: 2px dashed #ddd;
            border-radius: 10px;
            padding: 40px;
            text-align: center;
            margin: 20px 0;
            transition: border-color 0.3s;
        }
        
        .file-upload:hover {
            border-color: #667eea;
        }
        
        .file-upload input[type="file"] {
            display: none;
        }
        
        .file-upload label {
            cursor: pointer;
            color: #667eea;
            font-weight: 600;
        }
        
        .alert {
            padding: 15px;
            border-radius: 8px;
            margin: 20px 0;
        }
        
        .alert-success {
            background: #d4edda;
            color: #155724;
            border: 1px solid #c3e6cb;
        }
        
        .alert-error {
            background: #f8d7da;
            color: #721c24;
            border: 1px solid #f5c6cb;
        }
        
        .hidden {
            display: none;
        }
        
        .login-form {
            max-width: 400px;
            margin: 100px auto;
            background: white;
            padding: 30px;
            border-radius: 10px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.1);
        }
        
        .login-form h2 {
            text-align: center;
            margin-bottom: 20px;
            color: #333;
        }
    </style>
</head>
<body>
    <div id="loginForm" class="login-form">
        <h2>🔐 Вход в админ-панель</h2>
        <form onsubmit="login(event)">
            <div class="form-group">
                <label for="password">Пароль:</label>
                <input type="password" id="password" required>
            </div>
            <button type="submit" class="btn btn-primary" style="width: 100%;">Войти</button>
        </form>
    </div>
    
    <div id="adminPanel" class="container hidden">
        <div class="header">
            <h1>🛍️ Админ-панель магазина</h1>
            <p>Управление товарами, заказами и настройками</p>
        </div>
        
        <div class="tabs">
            <button class="tab active" onclick="showTab('dashboard')">📊 Дашборд</button>
            <button class="tab" onclick="showTab('products')">📦 Товары</button>
            <button class="tab" onclick="showTab('orders')">🛒 Заказы</button>
            <button class="tab" onclick="showTab('discounts')">🎯 Скидки</button>
            <button class="tab" onclick="showTab('import')">📥 Импорт</button>
        </div>
        
        <!-- Дашборд -->
        <div id="dashboard" class="tab-content active">
            <h2>📊 Общая статистика</h2>
            <div class="stats" id="statsContainer">
                <div class="stat-card">
                    <h3 id="totalOrders">-</h3>
                    <p>Всего заказов</p>
                </div>
                <div class="stat-card">
                    <h3 id="totalRevenue">-</h3>
                    <p>Общая выручка</p>
                </div>
                <div class="stat-card">
                    <h3 id="totalProducts">-</h3>
                    <p>Товаров в каталоге</p>
                </div>
                <div class="stat-card">
                    <h3 id="activeDiscounts">-</h3>
                    <p>Активных скидок</p>
                </div>
            </div>
        </div>
        
        <!-- Товары -->
        <div id="products" class="tab-content">
            <h2>📦 Управление товарами</h2>
            
            <div class="form-group">
                <button class="btn btn-primary" onclick="showProductForm()">➕ Добавить товар</button>
                <button class="btn btn-warning" onclick="exportProducts()">📤 Экспорт товаров</button>
            </div>
            
            <div id="productForm" class="hidden">
                <h3>Добавить/Редактировать товар</h3>
                <form id="productFormElement">
                    <input type="hidden" id="productId" value="">
                    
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
                        <label for="productCategory">Категория</label>
                        <select id="productCategory" required>
                            <option value="electronics">Электроника</option>
                            <option value="clothing">Одежда</option>
                            <option value="home">Для дома</option>
                            <option value="sports">Спорт</option>
                        </select>
                    </div>
                    
                    <div class="form-group">
                        <label for="productImage">URL изображения</label>
                        <input type="url" id="productImage">
                    </div>
                    
                    <div class="form-group">
                        <label for="productStock">Количество на складе</label>
                        <input type="number" id="productStock" min="0" value="0">
                    </div>
                    
                    <div class="form-group">
                        <label for="productDiscount">Скидка (%)</label>
                        <input type="number" id="productDiscount" min="0" max="100" value="0">
                    </div>
                    
                    <button type="submit" class="btn btn-success">💾 Сохранить товар</button>
                    <button type="button" class="btn btn-danger" onclick="hideProductForm()">❌ Отмена</button>
                </form>
            </div>
            
            <table class="table" id="productsTable">
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Название</th>
                        <th>Цена</th>
                        <th>Категория</th>
                        <th>Склад</th>
                        <th>Скидка</th>
                        <th>Действия</th>
                    </tr>
                </thead>
                <tbody id="productsTableBody">
                    <!-- Товары загружаются динамически -->
                </tbody>
            </table>
        </div>
        
        <!-- Заказы -->
        <div id="orders" class="tab-content">
            <h2>🛒 Управление заказами</h2>
            
            <div class="form-group">
                <button class="btn btn-primary" onclick="loadOrders()">🔄 Обновить</button>
                <button class="btn btn-success" onclick="exportOrders()">📤 Экспорт заказов</button>
            </div>
            
            <table class="table" id="ordersTable">
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Клиент</th>
                        <th>Телефон</th>
                        <th>Сумма</th>
                        <th>Статус</th>
                        <th>Дата</th>
                        <th>Действия</th>
                    </tr>
                </thead>
                <tbody id="ordersTableBody">
                    <!-- Заказы загружаются динамически -->
                </tbody>
            </table>
        </div>
        
        <!-- Скидки -->
        <div id="discounts" class="tab-content">
            <h2>🎯 Управление скидками</h2>
            
            <div class="form-group">
                <button class="btn btn-primary" onclick="showDiscountForm()">➕ Добавить скидку</button>
            </div>
            
            <div id="discountForm" class="hidden">
                <h3>Добавить/Редактировать скидку</h3>
                <form id="discountFormElement">
                    <input type="hidden" id="discountId" value="">
                    
                    <div class="form-group">
                        <label for="discountName">Название скидки</label>
                        <input type="text" id="discountName" required>
                    </div>
                    
                    <div class="form-group">
                        <label for="discountType">Тип скидки</label>
                        <select id="discountType" required>
                            <option value="percent">Процент (%)</option>
                            <option value="fixed">Фиксированная сумма (₽)</option>
                        </select>
                    </div>
                    
                    <div class="form-group">
                        <label for="discountValue">Размер скидки</label>
                        <input type="number" id="discountValue" step="0.01" required>
                    </div>
                    
                    <div class="form-group">
                        <label for="minOrderAmount">Минимальная сумма заказа (₽)</label>
                        <input type="number" id="minOrderAmount" step="0.01" value="0">
                    </div>
                    
                    <div class="form-group">
                        <label for="maxUses">Максимальное количество использований</label>
                        <input type="number" id="maxUses" min="0" placeholder="Без ограничений">
                    </div>
                    
                    <button type="submit" class="btn btn-success">💾 Сохранить скидку</button>
                    <button type="button" class="btn btn-danger" onclick="hideDiscountForm()">❌ Отмена</button>
                </form>
            </div>
            
            <table class="table" id="discountsTable">
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Название</th>
                        <th>Тип</th>
                        <th>Размер</th>
                        <th>Мин. сумма</th>
                        <th>Использований</th>
                        <th>Статус</th>
                        <th>Действия</th>
                    </tr>
                </thead>
                <tbody id="discountsTableBody">
                    <!-- Скидки загружаются динамически -->
                </tbody>
            </table>
        </div>
        
        <!-- Импорт -->
        <div id="import" class="tab-content">
            <h2>📥 Импорт товаров из Excel</h2>
            
            <div class="file-upload">
                <input type="file" id="excelFile" accept=".xlsx,.xls" onchange="handleFileSelect(event)">
                <label for="excelFile">📁 Выберите Excel файл для импорта товаров</label>
            </div>
            
            <div id="importPreview" class="hidden">
                <h3>Предварительный просмотр данных</h3>
                <div id="importTable"></div>
                <button class="btn btn-success" onclick="confirmImport()">✅ Подтвердить импорт</button>
                <button class="btn btn-danger" onclick="cancelImport()">❌ Отменить</button>
            </div>
            
            <div class="alert alert-success hidden" id="importSuccess">
                Товары успешно импортированы!
            </div>
            
            <div class="alert alert-error hidden" id="importError">
                Ошибка при импорте товаров!
            </div>
        </div>
    </div>

    <script>
        // Проверка авторизации
        function checkAuth() {
            const isLoggedIn = localStorage.getItem('admin_logged_in') === 'true';
            if (isLoggedIn) {
                document.getElementById('loginForm').classList.add('hidden');
                document.getElementById('adminPanel').classList.remove('hidden');
                loadDashboard();
            }
        }
        
        // Вход в систему
        function login(event) {
            event.preventDefault();
            const password = document.getElementById('password').value;
            const correctPassword = 'admin123'; // В реальном приложении это должно быть на сервере
            
            if (password === correctPassword) {
                localStorage.setItem('admin_logged_in', 'true');
                document.getElementById('loginForm').classList.add('hidden');
                document.getElementById('adminPanel').classList.remove('hidden');
                loadDashboard();
            } else {
                alert('Неверный пароль!');
            }
        }
        
        // Переключение между вкладками
        function showTab(tabName) {
            // Скрываем все вкладки
            document.querySelectorAll('.tab-content').forEach(tab => {
                tab.classList.remove('active');
            });
            
            // Убираем активный класс с кнопок
            document.querySelectorAll('.tab').forEach(btn => {
                btn.classList.remove('active');
            });
            
            // Показываем выбранную вкладку
            document.getElementById(tabName).classList.add('active');
            event.target.classList.add('active');
            
            // Загружаем данные для вкладки
            if (tabName === 'dashboard') {
                loadDashboard();
            } else if (tabName === 'products') {
                loadProducts();
            } else if (tabName === 'orders') {
                loadOrders();
            } else if (tabName === 'discounts') {
                loadDiscounts();
            }
        }
        
        // Загрузка дашборда
        async function loadDashboard() {
            try {
                const response = await fetch('/api/admin/stats');
                const stats = await response.json();
                
                document.getElementById('totalOrders').textContent = stats.total_orders || 0;
                document.getElementById('totalRevenue').textContent = (stats.total_revenue || 0) + '₽';
                document.getElementById('totalProducts').textContent = stats.total_products || 0;
                document.getElementById('activeDiscounts').textContent = stats.active_discounts || 0;
            } catch (error) {
                console.error('Ошибка загрузки статистики:', error);
            }
        }
        
        // Загрузка товаров
        async function loadProducts() {
            try {
                const response = await fetch('/api/admin/products');
                const products = await response.json();
                
                const tbody = document.getElementById('productsTableBody');
                tbody.innerHTML = products.map(product => `
                    <tr>
                        <td>${product.id}</td>
                        <td>${product.name}</td>
                        <td>${product.price}₽</td>
                        <td>${product.category}</td>
                        <td>${product.stock_quantity}</td>
                        <td>${product.discount_percent}%</td>
                        <td>
                            <button class="btn btn-primary" onclick="editProduct(${product.id})">✏️</button>
                            <button class="btn btn-danger" onclick="deleteProduct(${product.id})">🗑️</button>
                        </td>
                    </tr>
                `).join('');
            } catch (error) {
                console.error('Ошибка загрузки товаров:', error);
            }
        }
        
        // Загрузка заказов
        async function loadOrders() {
            try {
                const response = await fetch('/api/admin/orders');
                const orders = await response.json();
                
                const tbody = document.getElementById('ordersTableBody');
                tbody.innerHTML = orders.map(order => `
                    <tr>
                        <td>#${order.id}</td>
                        <td>${order.user_name}</td>
                        <td>${order.user_phone}</td>
                        <td>${order.total_amount}₽</td>
                        <td>${order.status}</td>
                        <td>${new Date(order.created_at).toLocaleDateString()}</td>
                        <td>
                            <button class="btn btn-primary" onclick="viewOrder(${order.id})">👁️</button>
                            <button class="btn btn-success" onclick="updateOrderStatus(${order.id}, 'completed')">✅</button>
                        </td>
                    </tr>
                `).join('');
            } catch (error) {
                console.error('Ошибка загрузки заказов:', error);
            }
        }
        
        // Загрузка скидок
        async function loadDiscounts() {
            try {
                const response = await fetch('/api/admin/discounts');
                const discounts = await response.json();
                
                const tbody = document.getElementById('discountsTableBody');
                tbody.innerHTML = discounts.map(discount => `
                    <tr>
                        <td>${discount.id}</td>
                        <td>${discount.name}</td>
                        <td>${discount.type === 'percent' ? 'Процент' : 'Фиксированная'}</td>
                        <td>${discount.value}${discount.type === 'percent' ? '%' : '₽'}</td>
                        <td>${discount.min_order}₽</td>
                        <td>${discount.used_count}/${discount.max_uses || '∞'}</td>
                        <td>${discount.is_active ? 'Активна' : 'Неактивна'}</td>
                        <td>
                            <button class="btn btn-primary" onclick="editDiscount(${discount.id})">✏️</button>
                            <button class="btn btn-danger" onclick="deleteDiscount(${discount.id})">🗑️</button>
                        </td>
                    </tr>
                `).join('');
            } catch (error) {
                console.error('Ошибка загрузки скидок:', error);
            }
        }
        
        // Показать форму товара
        function showProductForm() {
            document.getElementById('productForm').classList.remove('hidden');
            document.getElementById('productFormElement').reset();
            document.getElementById('productId').value = '';
        }
        
        // Скрыть форму товара
        function hideProductForm() {
            document.getElementById('productForm').classList.add('hidden');
        }
        
        // Показать форму скидки
        function showDiscountForm() {
            document.getElementById('discountForm').classList.remove('hidden');
            document.getElementById('discountFormElement').reset();
            document.getElementById('discountId').value = '';
        }
        
        // Скрыть форму скидки
        function hideDiscountForm() {
            document.getElementById('discountForm').classList.add('hidden');
        }
        
        // Обработка выбора файла
        function handleFileSelect(event) {
            const file = event.target.files[0];
            if (file) {
                console.log('Выбран файл:', file.name);
                // Здесь можно добавить предварительный просмотр файла
            }
        }
        
        // Загружаем данные при загрузке страницы
        document.addEventListener('DOMContentLoaded', function() {
            checkAuth();
        });
    </script>
</body>
</html>
        """
    
    def get_stats(self) -> Dict:
        """Получение статистики для дашборда"""
        try:
            orders = self.db.get_orders()
            total_orders = len(orders)
            total_revenue = sum(order['total_amount'] for order in orders)
            
            # Получаем количество товаров и скидок
            total_products = len(self.db.products)
            active_discounts = len([d for d in self.db.discounts if d['is_active']])
            
            return {
                'total_orders': total_orders,
                'total_revenue': round(total_revenue, 2),
                'total_products': total_products,
                'active_discounts': active_discounts
            }
        except Exception as e:
            return {'error': str(e)}
    
    def get_products(self) -> List[Dict]:
        """Получение списка товаров"""
        return self.db.products
    
    def get_orders(self) -> List[Dict]:
        """Получение списка заказов"""
        return self.db.get_orders()
    
    def get_discounts(self) -> List[Dict]:
        """Получение списка скидок"""
        return self.db.get_discounts()
    
    def add_product(self, product_data: Dict) -> int:
        """Добавление товара"""
        new_id = max([p['id'] for p in self.db.products], default=0) + 1
        product = {
            'id': new_id,
            'name': product_data['name'],
            'description': product_data.get('description', ''),
            'price': float(product_data['price']),
            'category': product_data['category'],
            'image': product_data.get('image', ''),
            'stock_quantity': int(product_data.get('stock_quantity', 0)),
            'discount_percent': int(product_data.get('discount_percent', 0))
        }
        self.db.products.append(product)
        return new_id
    
    def update_product(self, product_id: int, product_data: Dict) -> bool:
        """Обновление товара"""
        for i, product in enumerate(self.db.products):
            if product['id'] == product_id:
                self.db.products[i].update({
                    'name': product_data['name'],
                    'description': product_data.get('description', ''),
                    'price': float(product_data['price']),
                    'category': product_data['category'],
                    'image': product_data.get('image', ''),
                    'stock_quantity': int(product_data.get('stock_quantity', 0)),
                    'discount_percent': int(product_data.get('discount_percent', 0))
                })
                return True
        return False
    
    def delete_product(self, product_id: int) -> bool:
        """Удаление товара"""
        for i, product in enumerate(self.db.products):
            if product['id'] == product_id:
                del self.db.products[i]
                return True
        return False
