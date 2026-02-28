import pymysql
from dotenv import load_dotenv
import os
import pandas as pd

# Load CSV
load_dotenv()
df = pd.read_csv('/home/swiftcsv/mysite/medicine_basic_info.csv')

# Connect to MySQL
connection = pymysql.connect(
    host='swiftcsv.mysql.pythonanywhere-services.com',
    user='swiftcsv',
    password=os.getenv("PYMYSQL_PASS"),
    database='swiftcsv$meddb'
)

cursor = connection.cursor()

# Insert data row by row
for _, row in df.iterrows():
    cursor.execute("""
        INSERT INTO medicine_basic_info (
            medicine_id, name, composition, category
        )
        VALUES (%s, %s, %s, %s)
    """, tuple(row))

connection.commit()
cursor.close()
connection.close()

print("✅ CSV data uploaded successfully!")
