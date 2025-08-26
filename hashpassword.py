import bcrypt

# Mật khẩu gốc
password = b"admin001"

# Sinh salt ngẫu nhiên và băm
hashed = bcrypt.hashpw(password, bcrypt.gensalt())

# In ra kết quả
print(hashed.decode())
