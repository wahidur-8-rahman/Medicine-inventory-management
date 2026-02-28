from flask import Flask, render_template, request, session, redirect, url_for
import pymysql
import os
from dotenv import load_dotenv
import pandas as pd
from datetime import datetime

app = Flask(__name__)
app.secret_key = "supersecretkey"  # required for session
load_dotenv()

def get_db_connection():
    return pymysql.connect(
        host='swiftcsv.mysql.pythonanywhere-services.com',
        user='swiftcsv',
        password=os.getenv("PYMYSQL_PASS"),
        database='swiftcsv$meddb'
    )

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/show', methods=['GET', 'POST'])
def show_inventory():
    connection = get_db_connection()

    # Filters and search
    search = request.args.get('search', '')
    composition_filter = request.args.get('composition', '')
    category_filter = request.args.get('category', '')
    price_filter = request.args.get('unit_price', '')

    # Pagination
    page = request.args.get('page', 1, type=int)
    per_page = 20
    offset = (page - 1) * per_page

    # Base query for counting total records
    count_query = "SELECT COUNT(*) as total FROM medicine_inventory WHERE 1=1"
    query = """SELECT medicine_id, name, composition, category, expiry_date,
               pack_size, unit_price, stock_quantity, location_rack
               FROM medicine_inventory WHERE 1=1"""
    params = []

    if search:
        query += " AND name LIKE %s"
        count_query += " AND name LIKE %s"
        params.append(f"%{search}%")
    if composition_filter:
        query += " AND composition = %s"
        count_query += " AND composition = %s"
        params.append(composition_filter)
    if category_filter:
        query += " AND category = %s"
        count_query += " AND category = %s"
        params.append(category_filter)
    if price_filter:
        query += " AND unit_price <= %s"
        count_query += " AND unit_price <= %s"
        params.append(price_filter)

    # Get total count
    total_records = pd.read_sql(count_query, connection, params=params)['total'].iloc[0]
    total_pages = (total_records + per_page - 1) // per_page  # Ceiling division

    # Add pagination to query
    query += f" LIMIT {per_page} OFFSET {offset}"

    df = pd.read_sql(query, connection, params=params)
    connection.close()

    # Get unique dropdown values
    connection = get_db_connection()
    compositions = pd.read_sql("SELECT DISTINCT composition FROM medicine_inventory", connection)['composition'].tolist()
    categories = pd.read_sql("SELECT DISTINCT category FROM medicine_inventory", connection)['category'].tolist()
    connection.close()

    return render_template(
        'inventory.html',
        table=df.to_dict(orient='records'),
        compositions=compositions,
        categories=categories,
        search=search,
        page=page,
        total_pages=total_pages,
        total_records=total_records
    )

@app.route('/add_to_cart/<medicine_id>')
def add_to_cart(medicine_id):
    connection = get_db_connection()
    df = pd.read_sql(
        "SELECT medicine_id, name, composition, category, unit_price FROM medicine_inventory WHERE medicine_id = %s",
        connection,
        params=[medicine_id]
    )

    if df.empty:
        connection.close()
        return "Medicine not found", 404

    # Insert into billing table
    cursor = connection.cursor()
    insert_query = """
        INSERT INTO billing (medicine_id, name, composition, category, unit_price)
        VALUES (%s, %s, %s, %s, %s)
    """
    cursor.execute(insert_query, (
        df.at[0, 'medicine_id'],
        df.at[0, 'name'],
        df.at[0, 'composition'],
        df.at[0, 'category'],
        float(df.at[0, 'unit_price'])
    ))
    connection.commit()
    cursor.close()
    connection.close()

    # Add to session cart
    if 'cart' not in session:
        session['cart'] = []

    # Check if item already exists in cart
    existing_item = None
    for item in session['cart']:
        if item['medicine_id'] == medicine_id:
            existing_item = item
            break

    if existing_item:
        # Increment quantity if item exists
        existing_item['quantity'] = existing_item.get('quantity', 1) + 1
    else:
        # Add new item with quantity 1
        item_data = df.to_dict(orient='records')[0]
        item_data['quantity'] = 1
        session['cart'].append(item_data)

    session.modified = True

    return redirect(url_for('show_inventory'))

@app.route('/billing')
def billing():
    cart = session.get('cart', [])

    # Calculate subtotal
    subtotal = sum(float(item['unit_price']) * item.get('quantity', 1) for item in cart)

    # Calculate discount (10%)
    discount_percent = 10
    discount_amount = subtotal * (discount_percent / 100)

    # Calculate amount after discount
    amount_after_discount = subtotal - discount_amount

    # Calculate GST (5%)
    gst_percent = 5
    gst_amount = amount_after_discount * (gst_percent / 100)

    # Calculate final total
    total = amount_after_discount + gst_amount

    # Generate invoice number and date
    invoice_number = f"INV-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    invoice_date = datetime.now().strftime('%d-%b-%Y')

    return render_template(
        'billing.html',
        cart=cart,
        subtotal=round(subtotal, 2),
        discount_percent=discount_percent,
        discount_amount=round(discount_amount, 2),
        amount_after_discount=round(amount_after_discount, 2),
        gst_percent=gst_percent,
        gst_amount=round(gst_amount, 2),
        total=round(total, 2),
        invoice_number=invoice_number,
        invoice_date=invoice_date
    )

@app.route('/confirm_checkout', methods=['POST'])
def confirm_checkout():
    cart = session.get('cart', [])
    
    if not cart:
        return redirect(url_for('billing'))
    
    connection = get_db_connection()
    cursor = connection.cursor()
    
    try:
        # Update stock quantity for each item in cart
        for item in cart:
            medicine_id = item['medicine_id']
            quantity = item.get('quantity', 1)
            
            # Reduce stock quantity
            update_query = """
                UPDATE medicine_inventory 
                SET stock_quantity = stock_quantity - %s 
                WHERE medicine_id = %s AND stock_quantity >= %s
            """
            cursor.execute(update_query, (quantity, medicine_id, quantity))
        
        connection.commit()
        cursor.close()
        connection.close()
        
        # Clear cart after successful checkout
        session.pop('cart', None)
        
        return redirect(url_for('show_inventory'))
        
    except Exception as e:
        cursor.close()
        connection.close()
        return f"Error during checkout: {str(e)}", 500

@app.route('/clear_cart')
def clear_cart():
    session.pop('cart', None)
    return redirect(url_for('show_inventory'))

@app.route('/expired_items')
def expired_items():
    connection = get_db_connection()
    
    # Query to get expired items sorted by expiry date (most expired first)
    query = """
        SELECT medicine_id, name, expiry_date, location_rack,
               DATEDIFF(CURDATE(), expiry_date) as days_expired
        FROM medicine_inventory
        WHERE expiry_date < CURDATE()
        ORDER BY expiry_date ASC
    """
    
    df = pd.read_sql(query, connection)
    connection.close()
    
    return render_template('expired_items.html', expired_items=df.to_dict(orient='records'))

@app.route('/remove_expired/<medicine_id>')
def remove_expired(medicine_id):
    connection = get_db_connection()
    cursor = connection.cursor()
    
    try:
        delete_query = "DELETE FROM medicine_inventory WHERE medicine_id = %s"
        cursor.execute(delete_query, (medicine_id,))
        connection.commit()
        cursor.close()
        connection.close()
        
        return redirect(url_for('expired_items'))
        
    except Exception as e:
        cursor.close()
        connection.close()
        return f"Error removing expired item: {str(e)}", 500

@app.route('/add_medicine', methods=['GET', 'POST'])
def add_medicine():
    if request.method == 'GET':
        # Get unique values for dropdowns
        connection = get_db_connection()
        suppliers = pd.read_sql("SELECT DISTINCT supplier_name FROM medicine_inventory", connection)['supplier_name'].tolist()
        categories = pd.read_sql("SELECT DISTINCT category FROM medicine_inventory", connection)['category'].tolist()
        locations = pd.read_sql("SELECT DISTINCT location_rack FROM medicine_inventory", connection)['location_rack'].tolist()
        connection.close()

        return render_template('add_medicine.html',
                             suppliers=suppliers,
                             categories=categories,
                             locations=locations)

    elif request.method == 'POST':
        connection = get_db_connection()
        cursor = connection.cursor()

        try:
            # Get the last medicine_id and increment
            cursor.execute("SELECT medicine_id FROM medicine_inventory ORDER BY medicine_id DESC LIMIT 1")
            result = cursor.fetchone()

            if result:
                last_id = result[0]  # e.g., 'MED200'
                num = int(last_id.replace('MED', ''))
                new_id = f'MED{num + 1:03d}'  # MED201, MED202, etc.
            else:
                new_id = 'MED001'

            # Get form data
            name = request.form.get('name')
            composition = request.form.get('composition')
            category = request.form.get('category')
            supplier_name = request.form.get('supplier_name')
            supplier_contact = request.form.get('supplier_contact')
            batch_no = request.form.get('batch_no')
            mfg_date = request.form.get('mfg_date')
            expiry_date = request.form.get('expiry_date')
            pack_size = request.form.get('pack_size')
            unit_price = float(request.form.get('unit_price'))
            stock_quantity = int(request.form.get('stock_quantity'))
            reorder_level = int(request.form.get('reorder_level'))
            location_rack = request.form.get('location_rack')
            prescription_required = request.form.get('prescription_required') == 'on'

            # Insert into database
            insert_query = """
                INSERT INTO medicine_inventory
                (medicine_id, name, composition, category, supplier_name, supplier_contact,
                 batch_no, mfg_date, expiry_date, pack_size, unit_price, stock_quantity,
                 reorder_level, location_rack, prescription_required, added_on)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CURDATE())
            """

            cursor.execute(insert_query, (
                new_id, name, composition, category, supplier_name, supplier_contact,
                batch_no, mfg_date, expiry_date, pack_size, unit_price, stock_quantity,
                reorder_level, location_rack, prescription_required
            ))

            connection.commit()
            cursor.close()
            connection.close()

            return redirect(url_for('show_inventory'))

        except Exception as e:
            cursor.close()
            connection.close()
            return f"Error adding medicine: {str(e)}", 500