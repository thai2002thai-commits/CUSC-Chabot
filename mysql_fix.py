import mysql.connector

conn = mysql.connector.connect(
    host="localhost",
    user="root",
    password="mkmkmkmk",
    database="Files_Database"
)

cursor = conn.cursor()

# Xóa cột 'userid' nếu tồn tại
try:
    cursor.execute("ALTER TABLE openai_api_usage DROP COLUMN user_id")
    print("✅ Đã xóa cột 'user_id'")
except mysql.connector.Error as e:
    print("⚠️ Lỗi khi xóa cột 'user_id':", e)

# Bước 2: Thêm cột username (cho phép NULL trước)
try:
    cursor.execute("ALTER TABLE openai_api_usage ADD COLUMN username VARCHAR(100)")
    print("✅ Đã thêm cột 'username' (tạm thời cho phép NULL)")
except mysql.connector.Error as e:
    print("⚠️ Không thể thêm cột 'username':", e)

conn.commit()
cursor.close()
conn.close()
