from ldap3 import Server, Connection, SIMPLE, SUBTREE, ALL
import mysql.connector

# Cấu hình LDAP
LDAP_SERVER = "ldap://172.16.160.4:389"  # đúng địa chỉ có dữ liệu
LDAP_BASE_DN = "dc=cusc,dc=ctu,dc=vn"
LDAP_ADMIN_DN = "admin_server"
LDAP_ADMIN_PASSWORD = "admin@$erv3r"

# Cấu hình MySQL
MYSQL_CONFIG = {
    "host": "localhost",
    "database": "Files_Database",
    "user": "root",
    "password": "mkmkmkmk"
}

def get_user_dn(username):
    """Tìm DN đầy đủ của user dựa vào sAMAccountName"""
    try:
        server = Server(LDAP_SERVER, get_info=ALL)
        conn = Connection(server, user=LDAP_ADMIN_DN, password=LDAP_ADMIN_PASSWORD, auto_bind=True)

        conn.search(
            search_base=LDAP_BASE_DN,
            search_filter=f"(sAMAccountName={username})",  # ✅ Sửa đúng filter
            search_scope=SUBTREE,
            attributes=['distinguishedName']
        )

        if conn.entries:
            user_dn = conn.entries[0].entry_dn
            conn.unbind()
            return user_dn
        else:
            conn.unbind()
            return None
    except Exception as e:
        print("LDAP search error:", e)
        return None

def authenticate_ldap_user(username, password):
    """Xác thực bằng tài khoản người dùng"""
    user_dn = get_user_dn(username)
    if not user_dn:
        return False

    try:
        server = Server(LDAP_SERVER)
        conn = Connection(server, user=user_dn, password=password, authentication=SIMPLE, auto_bind=True)
        conn.unbind()
        return True
    except Exception as e:
        print("LDAP bind failed:", e)
        return False

def get_user_metadata(username: str) -> dict:
    """Lấy thông tin phụ từ MySQL"""
    try:
        conn = mysql.connector.connect(**MYSQL_CONFIG)
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT role, personal_title, personal_role
            FROM user_metadata
            WHERE username = %s
        """, (username,))
        result = cursor.fetchone()
        cursor.close()
        conn.close()
        return result or {}
    except Exception as e:
        print("Metadata query error:", e)
        return {}

def login_via_ldap(username: str, password: str) -> dict:
    """Xác thực LDAP và trả về metadata"""
    if not authenticate_ldap_user(username, password):
        return {"success": False, "message": "LDAP login failed"}

    metadata = get_user_metadata(username)
    return {
        "success": True,
        "username": username,
        "role": metadata.get("role", "user"),
        "personal_title": metadata.get("personal_title", ""),
        "personal_role": metadata.get("personal_role", "")
    }
