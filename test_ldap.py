from ldap3 import Server, Connection, ALL, SUBTREE

# Cấu hình kết nối
LDAP_SERVER = 'ldap://172.16.160.4:389'
USERNAME = 'admin_server'
PASSWORD = 'admin@$erv3r'
BASE_DNS = [
    'OU=BAN GIAM DOC,DC=CUSC,DC=CTU,DC=VN',
    'OU=BP.DAOTAO,DC=CUSC,DC=CTU,DC=VN',
    'OU=BP.HANHCHANH,DC=CUSC,DC=CTU,DC=VN',
    'OU=BP.PHANMEM,DC=CUSC,DC=CTU,DC=VN',
    'OU=RD,DC=CUSC,DC=CTU,DC=VN',
    'OU=P.QTCL,DC=CUSC,DC=CTU,DC=VN',
]
SEARCH_FIELD = 'sAMAccountName'
ACCOUNT_TO_FIND = 'nhviet'  # Thay bằng username bạn muốn tìm

def main():
    # Kết nối đến LDAP server
    server = Server(LDAP_SERVER, get_info=ALL)
    conn = Connection(server, user=USERNAME, password=PASSWORD, auto_bind=True)

    print(f"Đã kết nối đến LDAP server: {LDAP_SERVER}")

    # Duyệt qua các baseDN để tìm tài khoản
    for base_dn in BASE_DNS:
        search_filter = f"(&(objectClass=person)({SEARCH_FIELD}={ACCOUNT_TO_FIND}))"

        print(f"\n🔍 Tìm trong: {base_dn}")
        conn.search(
            search_base=base_dn,
            search_filter=search_filter,
            search_scope=SUBTREE,
            attributes=['cn', 'sAMAccountName', 'distinguishedName', 'mail']
        )

        if conn.entries:
            for entry in conn.entries:
                print("✅ Tìm thấy người dùng:")
                print(entry)
            break
        else:
            print("❌ Không tìm thấy trong OU này.")

    conn.unbind()

if __name__ == "__main__":
    main()
